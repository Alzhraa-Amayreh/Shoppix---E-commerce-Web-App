"""SCRUM-16: show a read-only order preview before the customer places an order."""
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from accounts.models import User
from cart.api import IsCustomer
from cart.services import snapshot
from .pricing import CheckoutError, calculate_totals


@login_required
@require_GET
def page(request):
    if request.user.role != User.Role.CUSTOMER:
        raise PermissionDenied
    return render(request, "orders/checkout.html")


@never_cache
@api_view(["GET"])
@permission_classes([IsCustomer])
def preview(request):
    # Use the signed-in customer's current cart. Placing an order must recheck it.
    cart = snapshot(request.user)
    try:
        totals = calculate_totals(cart)
    except CheckoutError as error:
        return Response({"detail": str(error)}, status=400)
    # Match the cart API's two-decimal strings without floating-point conversion.
    return Response({**cart, **{name: str(amount) for name, amount in totals.items()}})

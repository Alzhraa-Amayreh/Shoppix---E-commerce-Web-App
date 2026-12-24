"""Customer checkout preview and order placement."""
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from accounts.models import User
from cart.api import IsCustomer
from cart.services import snapshot
from .placement import CartChanged, place_order, quote_id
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
    amounts = {name: str(amount) for name, amount in totals.items()}
    return Response({**cart, **amounts, "quote_id": quote_id(cart, totals)})


@api_view(["POST"])
@permission_classes([IsCustomer])
def place(request):
    data = request.data
    if not isinstance(data, dict):
        return Response({"detail": "Send an order as a JSON object."}, status=400)
    try:
        order, created = place_order(
            request.user, data.get("shipping_address"), data.get("payment_method"),
            data.get("quote_id"),
        )
    except CartChanged as error:
        return Response({"detail": str(error)}, status=409)
    except CheckoutError as error:
        return Response({"detail": str(error)}, status=400)

    return Response({
        "id": order.pk, "status": order.status, "total": str(order.total),
        "payment_method": order.payment.method, "payment_status": order.payment.status,
        "payment_url": reverse("payment", args=[order.pk]) if order.payment.method != "COD" else None,
        "tracking_url": reverse("tracking", args=[order.pk]),
    }, status=201 if created else 200)

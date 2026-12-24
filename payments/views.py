import os

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from accounts.models import User
from cart.api import IsCustomer
from orders.models import Order
from . import paypal
from .services import PaymentError, process


@login_required
@never_cache
@require_GET
def payment_page(request, pk):
    if request.user.role != User.Role.CUSTOMER:
        raise PermissionDenied
    if pk >= 2**63:
        raise Http404
    order = get_object_or_404(Order.objects.select_related("payment"), pk=pk,
                              user=request.user, payment__method__in=["PAYPAL", "CARD"])
    return render(request, "orders/payment.html", {
        "order": order, "mode": paypal.mode(),
        "client_id": os.getenv("PAYPAL_SANDBOX_CLIENT_ID", ""),
    })


@api_view(["POST"])
@permission_classes([IsCustomer])
def pay(request, pk):
    if not isinstance(request.data, dict):
        return Response({"detail": "Invalid payment request."}, status=400)
    try:
        payment = process(request.user, pk, request.data.get("action"), request.data.get("provider_id"))
    except PaymentError as error:
        return Response({"detail": str(error)}, status=409)
    except paypal.GatewayError:
        return Response({"detail": "Could not verify payment. Please retry this order."}, status=503)
    return Response({"status": payment.status, "provider_id": payment.transaction_ref})

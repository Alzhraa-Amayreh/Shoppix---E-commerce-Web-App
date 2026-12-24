"""SCRUM-20. Customers submit requests. Staff decisions are a separate step."""
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from cart.api import IsCustomer
from .models import Order, OrderRequest


def allowed_type(order, at=None):
    # BR-10/11. Never substitute the purchase date for an unknown delivery date.
    if order.status in ("Pending", "Processing", "Packaging"):
        return OrderRequest.Type.CANCEL
    if order.status == "Delivered" and order.delivered_at:
        window = timedelta(days=getattr(settings, "RETURN_WINDOW_DAYS", 7))
        elapsed = (at or timezone.now()) - order.delivered_at
        if timedelta(0) <= elapsed <= window:
            return OrderRequest.Type.RETURN
    return None


@never_cache
@api_view(["GET"])
@permission_classes([IsCustomer])
def history(request):
    orders = Order.objects.filter(user=request.user).order_by("-created_at", "-pk")
    return Response([{
        "id": order.pk, "status": order.status, "total": str(order.total),
        "created_at": order.created_at, "tracking_url": reverse("tracking", args=[order.pk]),
    } for order in orders])


def request_summary(order):
    records = list(order.requests.order_by("-created_at", "-pk").values(
        "id", "type", "reason", "status", "created_at",
    ))
    action = allowed_type(order)
    detail = ""
    if any(record["status"] == OrderRequest.Status.PENDING for record in records):
        action = None
        detail = "Your request is awaiting review."
    elif order.status == "Shipping":
        detail = "This order has shipped. You can request a return after delivery."
    elif order.status == "Delivered" and not action:
        detail = ("The return period has ended." if order.delivered_at
                  else "The delivery date is unavailable. Please contact the store.")
    elif not action:
        detail = "No further requests are available for this order."
    return {"requests": records, "allowed_type": action, "detail": detail}


@never_cache
@api_view(["GET", "POST"])
@permission_classes([IsCustomer])
@transaction.atomic
def requests(request, pk):
    if pk >= 2**63:
        return Response({"detail": "Order not found."}, status=404)
    orders = Order.objects.filter(user=request.user)
    if request.method == "GET":
        return Response(request_summary(get_object_or_404(orders, pk=pk)))

    # Serialize submissions with status changes so a shipment cannot race a cancellation.
    order = get_object_or_404(orders.select_for_update(), pk=pk)
    data = request.data
    if not isinstance(data, dict) or data.get("type") not in OrderRequest.Type.values:
        return Response({"detail": "Choose cancellation or return."}, status=400)
    reason = data.get("reason")
    if not isinstance(reason, str) or not reason.strip() or "\x00" in reason:
        return Response({"detail": "Enter a reason for this request."}, status=400)
    now = timezone.now()
    if data["type"] != allowed_type(order, at=now):
        return Response({"detail": "This order is not eligible for that request."}, status=400)
    try:
        # Only a pending request blocks another. A rejected one stays in the history.
        with transaction.atomic():
            OrderRequest.objects.create(order=order, type=data["type"], reason=reason.strip(), created_at=now)
    except IntegrityError:
        if not order.requests.filter(status=OrderRequest.Status.PENDING).exists():
            raise
        return Response({"detail": "A request is already pending for this order."}, status=409)
    return Response(request_summary(order), status=201)

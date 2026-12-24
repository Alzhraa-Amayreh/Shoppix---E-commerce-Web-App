from django.db import transaction
from django.utils import timezone

from accounts.notifications import notify_order
from shipping.services import request_delivery
from . import repository
from .models import OrderRequest


@transaction.atomic
def advance(order_id, new_status):
    order = repository.locked(order_id)
    if order.next_status is None or new_status != order.next_status:  # BR-12
        raise ValueError(f"Cannot move {order.status} to {new_status}")
    payment = getattr(order, "payment", None)
    if payment and payment.method != "COD" and payment.status != "Success":  # BR-07
        raise ValueError("Payment not confirmed")
    if new_status == "Shipping":
        # Request submission and review lock this same order before acting.
        if order.requests.filter(type=OrderRequest.Type.CANCEL, status=OrderRequest.Status.PENDING).exists():
            raise ValueError("Review the cancellation request before shipping.")
        request_delivery(order)
    order.status = new_status
    if new_status == "Delivered":
        order.delivered_at = timezone.now()
        order.save(update_fields=["status", "delivered_at"])
    else:
        order.save(update_fields=["status"])
    if new_status == "Delivered" and payment and payment.method == "COD":
        payment.status = "Success"
        payment.save(update_fields=["status"])
    notify_order(order, f"Order #{order.pk} is now {new_status}")
    return order

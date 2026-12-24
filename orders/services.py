from django.db import transaction
from django.utils import timezone

from accounts.models import Notification
from shipping.services import request_delivery
from . import repository


@transaction.atomic
def advance(order_id, new_status):
    order = repository.locked(order_id)
    if new_status != order.next_status:  # BR-12
        raise ValueError(f"Cannot move {order.status} to {new_status}")
    payment = getattr(order, "payment", None)
    if payment and payment.method != "COD" and payment.status != "Success":  # BR-07
        raise ValueError("Payment not confirmed")
    if new_status == "Shipping":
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
    Notification.objects.create(user=order.user, message=f"Order #{order.pk} is now {new_status}")
    return order

# Repository pattern: order queries live here
from .models import Order


def all_orders():
    return Order.objects.select_related("user", "payment").order_by("-created_at")


def customer_order(user, order_id):
    return Order.objects.filter(pk=order_id, user=user).first()  # BR-18


def locked(order_id):
    return Order.objects.select_for_update().get(pk=order_id)

"""Only a verified capture can confirm an electronic order and deduct inventory."""
from decimal import Decimal

from django.db import transaction
from django.shortcuts import get_object_or_404

from cart.services import snapshot
from orders.models import Order
from orders.placement import quote_id
from products.inventory import change_stock
from . import paypal
from .models import Payment


class PaymentError(ValueError):
    pass


@transaction.atomic
def process(user, pk, action, provider_id):
    if pk >= 2**63:
        raise PaymentError("Invalid order.")
    order = get_object_or_404(Order.objects.select_for_update(), pk=pk, user=user)
    payment = get_object_or_404(Payment.objects.select_for_update(), order=order)
    if payment.method not in ("CARD", "PAYPAL"):
        raise PaymentError("This order is not an electronic payment.")
    if payment.status != "Pending":
        return payment
    # Cancellation submission and staff decisions take this same order lock.
    # Check on both start and capture, even if an old payment tab is still open.
    hold = order.payment_hold_reason
    if hold:
        raise PaymentError(hold)

    mode = paypal.mode()
    if mode == "unavailable":
        raise paypal.GatewayError
    # Lock and check before capture. An old pending order cannot erase a newer cart.
    cart = snapshot(user, for_update=True)
    lines = cart["items"]
    expected = list(order.items.order_by("product_id").values_list("product_id", "quantity", "unit_price"))
    current = [(i["product_id"], i["quantity"], Decimal(i["unit_price"])) for i in lines]
    totals = {key: getattr(order, key) for key in ("subtotal", "tax", "shipping_fee", "total")}
    if (not lines or current != expected or order.checkout_quote != quote_id(cart, totals)
            or not all(i["enough_stock"] for i in lines)):
        raise PaymentError("Your cart, prices or stock changed. Review your cart before paying.")

    if action == "start":
        if not payment.transaction_ref:
            payment.transaction_ref = f"demo-{pk}" if mode == "demo" else paypal.create(order)
            payment.save(update_fields=["transaction_ref"])
        return payment

    ref = payment.transaction_ref
    if not ref or ref != provider_id or ref.startswith("demo-") != (mode == "demo"):
        raise PaymentError("Start payment for this order first.")
    try:
        if mode == "sandbox" and action == "capture":
            paypal.capture(order, ref)
        elif mode == "demo" and action == "demo-decline":
            raise paypal.Declined
        elif mode != "demo" or action != "demo-approve":
            raise PaymentError("Invalid payment action.")
    except paypal.Declined:
        payment.status = "Failed"
    else:
        for item in lines:
            change_stock(item["product_id"], -item["quantity"])
        user.cart_items.filter(pk__in=[i["id"] for i in lines]).delete()
        payment.status = "Success"
    payment.save(update_fields=["status"])
    return payment

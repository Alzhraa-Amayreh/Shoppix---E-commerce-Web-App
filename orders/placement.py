"""SCRUM-17. Turn a reviewed cart into an order using the database prices."""
import json
from decimal import Decimal
from hashlib import sha256

from django.db import transaction

from accounts.models import User
from cart.services import snapshot
from payments.models import Payment
from products.inventory import change_stock
from .models import Order, OrderItem
from .pricing import CheckoutError, calculate_totals


class CartChanged(CheckoutError):
    """The customer must review the latest cart before submitting again."""


def quote_id(cart, totals):
    # A new cart containing the same products has different row IDs.
    lines = sorted((i["id"], i["product_id"], i["quantity"], i["unit_price"])
                   for i in cart["items"])
    data = json.dumps([lines, totals], sort_keys=True, default=str)
    return sha256(data.encode()).hexdigest()


def pending_payment(user, address, method, totals, items):
    # A pending electronic order keeps its cart. A retry must not duplicate it.
    candidates = Order.objects.filter(
        user=user, status="Pending", shipping_address=address, **totals,
        payment__method=method, payment__status="Pending",
    ).prefetch_related("items")
    expected = sorted((i["product_id"], i["quantity"], Decimal(i["unit_price"])) for i in items)
    for order in candidates:
        actual = sorted((i.product_id, i.quantity, i.unit_price) for i in order.items.all())
        if actual == expected:
            return order
    return None


@transaction.atomic
def place_order(user, address, method, reviewed_quote):
    if not isinstance(address, str) or not address.strip() or "\x00" in address:
        raise CheckoutError("Enter a delivery address.")
    if method not in ("COD", "PAYPAL", "CARD"):
        raise CheckoutError("Choose a payment method.")
    address = address.strip()

    # Serialize submissions by one customer, then lock the products in a stable order.
    User.objects.select_for_update().get(pk=user.pk)
    cart = snapshot(user, for_update=True)
    totals = calculate_totals(cart)
    if not reviewed_quote or reviewed_quote != quote_id(cart, totals):
        raise CartChanged("Your cart or its prices changed. Review the updated total and try again.")

    items = cart["items"]
    if method != "COD":
        existing = pending_payment(user, address, method, totals, items)
        if existing:
            return existing, False

    order = Order.objects.create(user=user, shipping_address=address, **totals)
    OrderItem.objects.bulk_create([
        OrderItem(order=order, product_id=item["product_id"], quantity=item["quantity"],
                  unit_price=Decimal(item["unit_price"]))
        for item in items
    ])
    Payment.objects.create(order=order, method=method)

    # BR-07/08: only COD is confirmed here. Online orders await payment success.
    if method == "COD":
        for item in items:
            try:
                change_stock(item["product_id"], -item["quantity"])
            except ValueError as error:
                raise CartChanged("Stock changed. Please update your cart.") from error
        user.cart_items.filter(pk__in=[item["id"] for item in items]).delete()
    return order, True

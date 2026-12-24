"""SCRUM-16 / BR-06. Price a customer's current, server-side cart."""
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings

CENT = Decimal("0.01")
# All four money columns on Order have 10 digits, including two decimals.
MAX_AMOUNT = Decimal("99999999.99")


class CheckoutError(ValueError):
    """The customer needs to update the cart before continuing."""


def calculate_totals(cart):
    """Accept a cart.services.snapshot, never client-supplied prices or totals."""
    if not cart["items"]:
        raise CheckoutError("Your cart is empty. Add a product before checking out.")
    if any(not item["enough_stock"] for item in cart["items"]):
        raise CheckoutError("Some items are unavailable in this quantity. Please update your cart.")

    # The cart already sums current product prices times quantities.
    subtotal = Decimal(cart["subtotal"])
    rate = Decimal(str(getattr(settings, "CHECKOUT_TAX_RATE", "0.10")))
    shipping = Decimal(str(getattr(settings, "CHECKOUT_SHIPPING_FEE", "2.00")))
    shipping = shipping.quantize(CENT, rounding=ROUND_HALF_UP)
    # Round once on the goods subtotal, then add shipping once per order.
    tax = (subtotal * rate).quantize(CENT, rounding=ROUND_HALF_UP)
    total = subtotal + tax + shipping
    if total > MAX_AMOUNT:
        raise CheckoutError("Order total is too high. Reduce the quantities in your cart.")

    return {"subtotal": subtotal, "tax": tax, "shipping_fee": shipping, "total": total}

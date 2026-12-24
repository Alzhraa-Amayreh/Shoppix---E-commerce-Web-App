"""SCRUM-15. An item in a cart does not reserve or reduce stock."""
from decimal import Decimal

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.templatetags.static import static
from django.utils.text import slugify

from products.services import visible_products
from .models import CartItem


class CartError(ValueError):
    """A customer can correct this request and try again."""


def available(product):
    if not product.is_active or not product.category.is_active:
        return 0
    return product.quantity


def checked_quantity(requested, stock, existing=0):
    if type(requested) is not int or requested < 1:
        raise CartError("Enter a positive whole number.")
    if not stock:
        raise CartError("This product is unavailable.")
    if requested + existing > stock:
        raise CartError("Not enough stock for this quantity. Try a smaller amount.")
    return requested + existing


def snapshot(user, *, for_update=False):
    lines = user.cart_items.select_related("product__category").order_by("pk")
    if for_update:
        # Checkout must price and deduct the same locked products and cart rows.
        lines = lines.select_for_update().order_by("product_id")
    items = []
    subtotal = Decimal("0.00")
    count = 0
    for line in lines:
        product = line.product
        amount = product.price * line.quantity
        subtotal += amount
        count += line.quantity
        # The public catalog keeps exact inventory counts private.
        stock = available(product)
        items.append({
            "id": line.pk, "product_id": product.pk, "name": product.name,
            "image_url": product.image_url or static(f"images/products/{slugify(product.name)}.svg"),
            "quantity": line.quantity,
            "unit_price": str(product.price), "line_total": str(amount),
            "in_stock": stock > 0, "enough_stock": stock >= line.quantity,
        })
    return {"items": items, "item_count": count, "subtotal": str(subtotal)}


@transaction.atomic
def add_item(user, product_id, quantity):
    if type(product_id) is not int or not 0 < product_id < 2**63:
        raise CartError("Choose a valid product.")
    # SCRUM-12 and SCRUM-15 use the same catalog visibility rules.
    product = get_object_or_404(visible_products(), pk=product_id)
    stock = available(product)
    checked_quantity(quantity, stock)
    line, created = CartItem.objects.select_for_update().get_or_create(
        user=user, product=product, defaults={"quantity": quantity},
    )
    if not created:
        line.quantity = checked_quantity(quantity, stock, line.quantity)
        line.save(update_fields=["quantity"])
    return created


def _owned_item(user, item_id):
    lines = user.cart_items.select_for_update().select_related("product__category")
    return get_object_or_404(lines, pk=item_id)


@transaction.atomic
def set_quantity(user, item_id, quantity):
    line = _owned_item(user, item_id)
    line.quantity = checked_quantity(quantity, available(line.product))
    line.save(update_fields=["quantity"])


@transaction.atomic
def remove_item(user, item_id):
    _owned_item(user, item_id).delete()

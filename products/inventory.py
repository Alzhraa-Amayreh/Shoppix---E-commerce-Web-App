# Observer pattern: stock changes send a signal, the alert receiver reacts to it
from django.db import transaction
from django.dispatch import Signal, receiver

from accounts.models import Notification, User
from .models import Product

stock_changed = Signal()


@transaction.atomic
def change_stock(product_id, delta):
    """delta < 0 for a purchase, > 0 for a cancellation or return."""
    product = Product.objects.select_for_update().get(pk=product_id)
    if product.quantity + delta < 0:
        raise ValueError("Insufficient stock")
    product.quantity += delta
    product.save(update_fields=["quantity"])
    stock_changed.send(sender=Product, product=product)
    return product


@receiver(stock_changed)
def alert_admins(sender, product, **kwargs):
    if product.is_low:
        for admin in User.objects.filter(role=User.Role.ADMIN, is_active=True):
            Notification.objects.create(user=admin, message=f"Low stock: {product.name} ({product.quantity})")

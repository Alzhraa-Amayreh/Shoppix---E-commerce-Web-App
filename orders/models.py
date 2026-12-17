from django.conf import settings
from django.db import models

from products.models import Product


class Order(models.Model):
    FLOW = ["Pending", "Processing", "Packaging", "Shipping", "Delivered"]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    shipping_address = models.TextField()
    subtotal = models.DecimalField(max_digits=10, decimal_places=2)
    tax = models.DecimalField(max_digits=10, decimal_places=2)
    shipping_fee = models.DecimalField(max_digits=10, decimal_places=2)
    total = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(max_length=12, choices=[(s, s) for s in FLOW], default="Pending")
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def next_status(self):
        i = self.FLOW.index(self.status)
        return self.FLOW[i + 1] if i + 1 < len(self.FLOW) else None


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT)  # BR-16
    quantity = models.PositiveIntegerField()
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)

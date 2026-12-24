from django.conf import settings
from django.db import models


class CartItem(models.Model):
    # FR-07: each row belongs directly to a customer and a product.
    id = models.BigAutoField(primary_key=True, db_column="cart_item_id")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="cart_items")
    product = models.ForeignKey("products.Product", on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField(default=1)

    class Meta:
        db_table = "Cart_Items"
        constraints = [
            models.UniqueConstraint(fields=["user", "product"], name="cart_product_once"),
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name="cart_positive_quantity"),
        ]

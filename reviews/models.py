from django.conf import settings
from django.db import models


class Review(models.Model):
    id = models.BigAutoField(primary_key=True, db_column="review_id")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    product = models.ForeignKey("products.Product", on_delete=models.PROTECT, related_name="reviews")
    # BR-13: a second delivered order for the same product earns a new review.
    order = models.ForeignKey("orders.Order", on_delete=models.PROTECT, related_name="reviews")
    rating = models.PositiveSmallIntegerField()
    comment = models.TextField()

    class Meta:
        db_table = "Reviews"
        constraints = [
            models.UniqueConstraint(fields=["order", "product"], name="review_once_per_order_product"),
            models.CheckConstraint(condition=models.Q(rating__range=(1, 5)), name="rating_one_to_five"),
        ]

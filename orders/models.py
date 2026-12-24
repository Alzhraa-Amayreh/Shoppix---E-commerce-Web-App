from django.conf import settings
from django.db import models
from django.utils import timezone

from products.models import Product


class Order(models.Model):
    FLOW = ["Pending", "Processing", "Packaging", "Shipping", "Delivered"]
    # Only a request decision can enter these states, never routine advancement.
    TERMINAL = ["Cancelled", "Returned"]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    shipping_address = models.TextField()
    subtotal = models.DecimalField(max_digits=10, decimal_places=2)
    tax = models.DecimalField(max_digits=10, decimal_places=2)
    shipping_fee = models.DecimalField(max_digits=10, decimal_places=2)
    total = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(max_length=12, choices=[(s, s) for s in FLOW + TERMINAL], default="Pending")
    created_at = models.DateTimeField(auto_now_add=True)

    # The return window starts at delivery, not when the customer placed the order.
    delivered_at = models.DateTimeField(null=True, blank=True)

    # Electronic retries belong to the exact cart rows reviewed at checkout.
    # COD and orders predating the checkout link have no stored quote.
    checkout_quote = models.CharField(max_length=64, blank=True, default="", editable=False)

    @property
    def cancellation_pending(self):
        return self.requests.filter(
            type=OrderRequest.Type.CANCEL, status=OrderRequest.Status.PENDING,
        ).exists()

    @property
    def payment_hold_reason(self):
        if self.status != "Pending":
            return "This order is no longer awaiting payment."
        if self.cancellation_pending:
            return "Payment is paused while your cancellation request is under review."
        if not self.checkout_quote:
            # A legacy order cannot safely claim the customer's current cart.
            return "We cannot verify this older checkout. Contact the store before paying."
        return ""

    @property
    def next_status(self):
        if self.status not in self.FLOW:
            return None
        i = self.FLOW.index(self.status)
        return self.FLOW[i + 1] if i + 1 < len(self.FLOW) else None


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT)  # BR-16
    quantity = models.PositiveIntegerField()
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)


class OrderRequest(models.Model):
    class Type(models.TextChoices):
        CANCEL = "Cancel", "Cancellation"
        RETURN = "Return", "Return"

    class Status(models.TextChoices):
        PENDING = "Pending"
        APPROVED = "Approved"
        REJECTED = "Rejected"

    id = models.BigAutoField(primary_key=True, db_column="request_id")
    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="requests")
    type = models.CharField(max_length=6, choices=Type.choices)
    reason = models.TextField()
    # True/False for approved returns. Null for every other request.
    resale_approved = models.BooleanField(null=True, editable=False)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        db_table = "Order_Requests"
        constraints = [
            models.UniqueConstraint(fields=["order"], condition=models.Q(status="Pending"),
                                    name="one_pending_request_per_order"),
        ]

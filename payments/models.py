from django.db import models


class Payment(models.Model):
    order = models.OneToOneField("orders.Order", on_delete=models.CASCADE)
    method = models.CharField(max_length=10)  # COD / PAYPAL / CARD
    status = models.CharField(max_length=10, default="Pending")  # Pending / Success / Failed
    transaction_ref = models.CharField(max_length=100, blank=True)

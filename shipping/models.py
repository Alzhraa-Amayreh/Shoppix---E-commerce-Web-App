from django.db import models


class Shipment(models.Model):
    order = models.OneToOneField("orders.Order", on_delete=models.CASCADE)
    tracking_number = models.CharField(max_length=50, unique=True)
    status = models.CharField(max_length=20, default="Requested")

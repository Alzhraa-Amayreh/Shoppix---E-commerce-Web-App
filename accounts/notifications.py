"""SCRUM-19: order events belong to the customer who placed the order."""
from decimal import Decimal

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver

from payments.models import Payment
from .models import Notification


def notify_order(order, message, *, once=False):
    """Save the inbox entry with the order, and send email only after commit."""
    customer = order.user
    if once:
        # A payment provider may report success more than once, even after a read.
        notice, created = Notification.objects.get_or_create(user=customer, message=message)
        if not created:
            return notice
    else:
        notice = Notification.objects.create(user=customer, message=message)

    # A mail outage must not turn a committed checkout into a failed request.
    subject = f"Shoppix order #{order.pk}"
    recipient = customer.email
    transaction.on_commit(
        lambda: send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, [recipient]),
        robust=True,
    )
    return notice


def confirms_order(method, status, created):
    # Collecting cash on delivery is not a second order confirmation.
    if method == "COD":
        return created and status == "Pending"
    return method in ("PAYPAL", "CARD") and status == "Success"


@receiver(post_save, sender=Payment)
def payment_saved(sender, instance, created, raw, update_fields, **kwargs):
    if raw or (update_fields is not None and "status" not in update_fields):
        return
    if confirms_order(instance.method, instance.status, created):
        order = instance.order
        total = Decimal(str(order.total))
        notify_order(order, f"Order #{order.pk} is confirmed. Total ${total:.2f}.", once=True)

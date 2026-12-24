"""SCRUM-22: staff review whole-order cancellation and return requests."""
from django.db import transaction
from django.db.models import Sum
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.views.decorators.cache import never_cache
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from accounts.models import User
from accounts.notifications import notify_order
from payments.models import Payment
from products.inventory import change_stock
from .models import Order, OrderRequest
from .order_requests import allowed_type


class CanReviewOrders(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        return user.is_authenticated and (user.is_superuser or user.role in (User.Role.ADMIN, User.Role.MANAGER))


def stock_was_deducted(payment):
    # COD is deducted at checkout, electronic orders only after payment succeeds.
    return payment is not None and (
        payment.method == "COD" or
        (payment.method in ("PAYPAL", "CARD") and payment.status == "Success")
    )


@never_cache
@api_view(["GET"])
@permission_classes([CanReviewOrders])
def pending(request):
    queue = OrderRequest.objects.filter(status=OrderRequest.Status.PENDING).select_related(
        "order__user", "order__payment",
    ).prefetch_related("order__items__product").order_by("created_at", "pk")
    return Response([{
        "id": entry.pk, "order_id": entry.order_id, "order_status": entry.order.status,
        "customer": entry.order.user.username, "type": entry.type, "reason": entry.reason,
        "created_at": entry.created_at,
        "items": [{"name": line.product.name, "quantity": line.quantity} for line in entry.order.items.all()],
        "can_approve": entry.type == allowed_type(entry.order, at=entry.created_at),
        "stock_deducted": stock_was_deducted(getattr(entry.order, "payment", None)),
        "decision_url": reverse("decide_request", args=[entry.pk]),
    } for entry in queue])


@transaction.atomic
def review(pk, status, resale_approved):
    # Match the payment and shipping lock order. A second reviewer must see the first decision.
    order_id = get_object_or_404(OrderRequest.objects.only("order_id"), pk=pk).order_id
    order = Order.objects.select_for_update().get(pk=order_id)
    payment = Payment.objects.select_for_update().filter(order=order).first()
    entry = get_object_or_404(order.requests.select_for_update(), pk=pk)
    if entry.status != OrderRequest.Status.PENDING:
        raise ValueError("This request has already been reviewed.")

    restored = False
    if status == OrderRequest.Status.APPROVED:
        # The return window applies when the customer submits, even if review is later.
        if entry.type != allowed_type(order, at=entry.created_at):
            raise ValueError("This order is no longer eligible for approval.")
        is_return = entry.type == OrderRequest.Type.RETURN
        if is_return:
            if type(resale_approved) is not bool:
                raise ValidationError({"detail": "Choose whether all returned items are fit for resale."})
            entry.resale_approved = resale_approved

        if stock_was_deducted(payment) and (not is_return or resale_approved):
            # Group repeated product rows and lock stock in product order.
            items = order.items.values("product_id").annotate(units=Sum("quantity")).order_by("product_id")
            for line in items:
                change_stock(line["product_id"], line["units"])
                restored = True
        order.status = "Returned" if is_return else "Cancelled"
        order.save(update_fields=["status"])

    entry.status = status
    entry.save(update_fields=["status", "resale_approved"])
    notify_order(order, f"Order #{order.pk} — {entry.get_type_display()} request {status.lower()}.")
    return {"id": pk, "status": status, "order_status": order.status, "stock_restored": restored}


@api_view(["PATCH"])
@permission_classes([CanReviewOrders])
def decide(request, pk):
    if pk >= 2**63:
        raise Http404
    data = request.data
    if not isinstance(data, dict) or data.get("status") not in (
        OrderRequest.Status.APPROVED, OrderRequest.Status.REJECTED,
    ):
        return Response({"detail": "Choose Approved or Rejected."}, status=400)
    try:
        return Response(review(pk, data["status"], data.get("resale_approved")))
    except ValueError as error:
        return Response({"detail": str(error)}, status=409)

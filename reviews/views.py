"""SCRUM-21. Public product feedback and verified customer submissions."""
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Avg
from django.shortcuts import get_object_or_404
from django.views.decorators.cache import never_cache
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from accounts.models import User
from orders.models import Order
from products.services import visible_products
from .models import Review


def validate_review(data):
    if not isinstance(data, dict):
        raise ValidationError({"detail": "Send the order, rating and comment together."})
    order_id, rating, comment = data.get("order_id"), data.get("rating"), data.get("comment")
    if type(order_id) is not int or not 0 < order_id < 2**63:
        raise ValidationError({"detail": "Select a delivered order."})
    if type(rating) is not int or not 1 <= rating <= 5:
        raise ValidationError({"detail": "Select a rating from 1 to 5."})
    if not isinstance(comment, str) or not comment.strip() or "\x00" in comment or len(comment) > 2000:
        raise ValidationError({"detail": "Write a comment of up to 2,000 characters."})
    return order_id, rating, comment.strip()


@transaction.atomic
def submit(user, product, purchases, data):
    order_id, rating, comment = validate_review(data)
    # Check ownership, delivery and the exact product again when the form is sent.
    order = purchases.select_for_update().filter(pk=order_id).first()
    if not order:
        raise PermissionDenied("Only customers who received this product can review it.")
    _, created = Review.objects.get_or_create(
        product=product, order=order, defaults={"user": user, "rating": rating, "comment": comment},
    )
    if not created:
        raise ValidationError({"detail": "You already reviewed this product for that order."})


@never_cache
@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def product_reviews(request, pk):
    product = get_object_or_404(visible_products(), pk=pk)
    user = request.user
    customer = user.is_authenticated and user.role == User.Role.CUSTOMER and not (
        user.is_staff or user.is_superuser
    )
    purchases = Order.objects.none()
    if customer:
        purchases = Order.objects.filter(user=user, status="Delivered", items__product=product)
    if request.method == "POST":
        if not customer:
            raise PermissionDenied("A customer account is required to review a product.")
        submit(user, product, purchases, request.data)

    # Never publish customer names, addresses or order IDs with reviews.
    reviews = product.reviews.order_by("-pk").values("rating", "comment")
    average = reviews.aggregate(value=Avg("rating"))["value"]
    page = Paginator(reviews, 10).get_page(request.query_params.get("page"))
    eligible = purchases.exclude(reviews__product=product).order_by("-pk").values_list("pk", flat=True)
    return Response({
        "count": page.paginator.count, "average": round(average, 1) if average else None,
        "results": list(page), "page": page.number, "pages": page.paginator.num_pages,
        "eligible_orders": list(eligible.distinct()),
    }, status=201 if request.method == "POST" else 200)

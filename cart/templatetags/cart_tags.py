from django import template
from django.db.models import Sum

register = template.Library()


@register.simple_tag
def cart_count(user):
    return user.cart_items.aggregate(count=Sum("quantity", default=0))["count"]

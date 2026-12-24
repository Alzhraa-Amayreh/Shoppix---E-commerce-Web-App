"""SCRUM-12: the catalog that customers are allowed to see."""
from decimal import Decimal, InvalidOperation

from django.db.models import Q

from .models import Category, Product


def visible_products():
    return (Product.objects.filter(is_active=True, category__is_active=True)
            .select_related("category").order_by("name", "pk"))


def visible_categories():
    return Category.objects.filter(is_active=True).order_by("name")


# SCRUM-13: Strategy pattern. Each sort option is an interchangeable strategy;
# adding a new one does not change the search code.
SORT_STRATEGIES = {
    "name": lambda qs: qs.order_by("name", "pk"),
    "price_asc": lambda qs: qs.order_by("price", "pk"),
    "price_desc": lambda qs: qs.order_by("-price", "pk"),
    "newest": lambda qs: qs.order_by("-pk"),
}


def sort_products(queryset, key):
    return SORT_STRATEGIES.get(key, SORT_STRATEGIES["name"])(queryset)


def parse_price(value):
    """Return a non-negative Decimal, or None for empty or invalid input."""
    try:
        price = Decimal(str(value).strip())
    except InvalidOperation:
        return None
    return price if price.is_finite() and price >= 0 else None


def search_products(params):
    products = visible_products()
    text = params.get("q", "").strip()
    if text:
        products = products.filter(Q(name__icontains=text) | Q(description__icontains=text))
    category = params.get("category", "")
    if category.isascii() and category.isdigit() and len(category) < 10:
        products = products.filter(category_id=int(category))
    low, high = parse_price(params.get("min_price", "")), parse_price(params.get("max_price", ""))
    if low is not None:
        products = products.filter(price__gte=low)
    if high is not None:
        products = products.filter(price__lte=high)
    if params.get("in_stock"):
        products = products.filter(quantity__gt=0)
    return sort_products(products, params.get("sort"))

"""SCRUM-12: the catalog that customers are allowed to see."""
from .models import Category, Product


def visible_products():
    return (Product.objects.filter(is_active=True, category__is_active=True)
            .select_related("category").order_by("name", "pk"))


def visible_categories():
    return Category.objects.filter(is_active=True).order_by("name")

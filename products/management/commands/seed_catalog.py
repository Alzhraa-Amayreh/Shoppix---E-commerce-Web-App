"""SCRUM-12: sample data. Run with: python manage.py seed_catalog"""
from django.core.management.base import BaseCommand

from products.models import Category, Product

SAMPLES = {
    "Electronics": [("Wireless Mouse", "25.00", 30), ("Headphones", "60.00", 12)],
    "Books": [("Clean Code", "35.00", 8), ("Design Patterns", "45.00", 0)],
    "Home": [("Desk Lamp", "18.50", 20)],
}


class Command(BaseCommand):
    help = "Add sample categories and products (safe to run more than once)."

    def handle(self, *args, **options):
        for category_name, products in SAMPLES.items():
            category, _ = Category.objects.get_or_create(name=category_name)
            for name, price, quantity in products:
                Product.objects.get_or_create(name=name, category=category, defaults={
                    "price": price, "quantity": quantity, "description": f"Sample item: {name}."})
        self.stdout.write("Sample catalog is ready.")

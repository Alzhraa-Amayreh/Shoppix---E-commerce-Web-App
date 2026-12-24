from django.core.management import call_command
from django.test import TestCase

from .models import Category, Product


def make(name, category, price=10, quantity=5, **extra):
    return Product.objects.create(name=name, category=category, price=price,
                                  quantity=quantity, description=extra.pop("description", "d"), **extra)


# SCRUM-12: integration tests
class BrowseProductsTests(TestCase):
    def setUp(self):
        books = Category.objects.create(name="Books")
        hidden = Category.objects.create(name="Old", is_active=False)
        self.visible = make("Python Book", books)
        self.inactive = make("Gone", books, is_active=False)
        make("Secret", hidden)

    def test_only_active_products_are_listed(self):
        results = self.client.get("/api/products/").json()["results"]
        self.assertEqual([p["name"] for p in results], ["Python Book"])
        self.assertNotIn("quantity", results[0])

    def test_detail_pages(self):
        self.assertContains(self.client.get(f"/products/{self.visible.pk}/"), "Python Book")
        self.assertEqual(self.client.get(f"/products/{self.inactive.pk}/").status_code, 404)
        self.assertEqual(self.client.get(f"/api/products/{self.inactive.pk}/").status_code, 404)

    def test_categories_and_home_page(self):
        self.assertEqual([c["name"] for c in self.client.get("/api/categories/").json()], ["Books"])
        self.assertContains(self.client.get("/"), "Python Book")

    def test_seed_can_run_twice(self):
        call_command("seed_catalog", verbosity=0)
        count = Product.objects.count()
        call_command("seed_catalog", verbosity=0)
        self.assertEqual(Product.objects.count(), count)

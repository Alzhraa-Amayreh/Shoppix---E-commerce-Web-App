from django.core.management import call_command
from unittest.mock import MagicMock

from django.test import SimpleTestCase, TestCase

from .models import Category, Product
from .services import parse_price, sort_products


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


# SCRUM-13: unit tests (the database is replaced by a mock)
class SortAndPriceUnitTests(SimpleTestCase):
    def test_sort_strategy_is_selected(self):
        queryset = MagicMock()
        sort_products(queryset, "price_desc")
        queryset.order_by.assert_called_once_with("-price", "pk")

    def test_unknown_sort_falls_back_to_name(self):
        queryset = MagicMock()
        sort_products(queryset, "hack")
        queryset.order_by.assert_called_once_with("name", "pk")

    def test_parse_price(self):
        self.assertEqual(parse_price(" 12.5 "), 12.5)
        for bad in ("", "abc", "-1", "NaN", "Infinity"):
            self.assertIsNone(parse_price(bad))


# SCRUM-13: integration tests
class SearchTests(TestCase):
    def setUp(self):
        self.books = Category.objects.create(name="Books")
        tech = Category.objects.create(name="Tech")
        make("Python Book", self.books, price=30)
        make("Java Book", self.books, price=20, quantity=0)
        make("Mouse", tech, price=10, description="for python developers")

    def names(self, **params):
        return [p["name"] for p in self.client.get("/api/products/", params).json()["results"]]

    def test_search_name_and_description(self):
        self.assertEqual(self.names(q="PYTHON"), ["Mouse", "Python Book"])

    def test_combined_filters_and_sort(self):
        self.assertEqual(self.names(category=self.books.pk, sort="price_asc"), ["Java Book", "Python Book"])
        self.assertEqual(self.names(min_price=15, max_price=25), ["Java Book"])
        self.assertEqual(self.names(in_stock=1, sort="price_desc"), ["Python Book", "Mouse"])

    def test_invalid_input_is_ignored(self):
        self.assertEqual(len(self.names(category="x", min_price="abc", sort="zzz")), 3)

    def test_web_page_filters(self):
        response = self.client.get("/", {"q": "java"})
        self.assertContains(response, "Java Book")
        self.assertNotContains(response, "Mouse")

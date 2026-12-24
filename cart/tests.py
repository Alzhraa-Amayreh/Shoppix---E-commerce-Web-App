from django.test import Client, SimpleTestCase, TestCase

from accounts.models import User
from products.models import Category, Product
from .models import CartItem
from .services import CartError, checked_quantity


class CartUnitTests(SimpleTestCase):
    def test_adding_and_replacing(self):
        self.assertEqual(checked_quantity(2, stock=5, existing=3), 5)
        self.assertEqual(checked_quantity(2, stock=5), 2)

    def test_non_positive_and_non_integer(self):
        for value in (None, 0, -1, 1.5, True, "3", [], {}):
            with self.subTest(value=value), self.assertRaises(CartError):
                checked_quantity(value, stock=10)

    def test_stock_is_checked_per_cart_line(self):
        with self.assertRaises(CartError):
            checked_quantity(2, stock=4, existing=3)
        with self.assertRaises(CartError):
            checked_quantity(1, stock=0)


# SCRUM-15: exercise the cart through the same session and API as the web page.
class CartIntegrationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create_user("sara", "sara@example.com")
        cls.category = Category.objects.create(name="Accessories")
        cls.product = Product.objects.create(
            category=cls.category, name="Tote bag", price="12.45", quantity=5)

    def setUp(self):
        self.client.force_login(self.customer)

    def add(self, **fields):
        data = {"product_id": self.product.pk, **fields}
        return self.client.post("/api/cart/items/", data, content_type="application/json")

    def update(self, item_id, quantity):
        return self.client.patch(f"/api/cart/items/{item_id}/", {"quantity": quantity},
                                 content_type="application/json")

    def test_duplicate_lines_and_zero_are_blocked_in_the_database(self):
        from django.db import IntegrityError, transaction

        data = {"user": self.customer, "product": self.product}
        with self.assertRaises(IntegrityError), transaction.atomic():
            CartItem.objects.create(**data, quantity=0)
        CartItem.objects.create(**data, quantity=1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            CartItem.objects.create(**data, quantity=1)

    def test_add_read_update_and_remove(self):
        self.assertEqual(self.client.get("/api/cart/").json()["items"], [])
        added = self.add(quantity=2, unit_price="0.01", subtotal="0.02")
        self.assertEqual(added.status_code, 201)
        item = added.json()["items"][0]
        self.assertEqual(item["product_id"], self.product.pk)
        self.assertEqual(item["unit_price"], "12.45")
        self.assertEqual(item["image_url"], "/static/images/products/tote-bag.svg")
        self.assertEqual(item["line_total"], "24.90")
        self.assertEqual(self.client.get("/api/cart/").json(), added.json())
        changed = self.update(item["id"], 3)
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(changed.json()["subtotal"], "37.35")
        self.assertEqual(CartItem.objects.get(user=self.customer).quantity, 3)
        removed = self.client.delete(f"/api/cart/items/{item['id']}/")
        self.assertEqual(removed.status_code, 200)
        self.assertEqual(removed.json()["items"], [])
        self.assertFalse(CartItem.objects.exists())
        self.product.refresh_from_db()
        self.assertEqual(self.product.quantity, 5)

    def test_repeat_add_merges_quantities_and_counts_all_units(self):
        self.assertEqual(self.add().status_code, 201)
        self.assertEqual(self.add(quantity=2).status_code, 200)
        self.assertEqual(CartItem.objects.get().quantity, 3)
        other = Product.objects.create(category=self.category, name="Pen", price="1.10", quantity=4)
        cart = self.add(product_id=other.pk, quantity=2).json()
        self.assertEqual(len(cart["items"]), 2)
        self.assertEqual(cart["item_count"], 5)
        self.assertEqual(cart["subtotal"], "39.55")

    def test_invalid_quantity_or_missing_product(self):
        for quantity in (0, -1, 1.5, True, None, 6):
            with self.subTest(quantity=quantity):
                self.assertEqual(self.add(quantity=quantity).status_code, 400)
        self.assertEqual(self.add(product_id=self.product.pk + 100).status_code, 404)
        self.assertFalse(CartItem.objects.exists())

    def test_stock_limit_applies_to_existing_line_without_reserving_units(self):
        item = self.add(quantity=4).json()["items"][0]
        rejected = self.add(quantity=2)
        self.assertContains(rejected, "Not enough stock", status_code=400)
        self.assertEqual(self.update(item["id"], 0).status_code, 400)
        self.assertEqual(self.update(item["id"], 6).status_code, 400)
        self.assertEqual(CartItem.objects.get().quantity, 4)
        self.product.refresh_from_db()
        self.assertEqual(self.product.quantity, 5)

    def test_price_and_availability_follow_catalog_changes(self):
        item = self.add(quantity=2).json()["items"][0]
        Product.objects.filter(pk=self.product.pk).update(price="3.80", quantity=1)
        cart = self.client.get("/api/cart/").json()
        self.assertEqual(cart["subtotal"], "7.60")
        line = cart["items"][0]
        self.assertTrue(line["in_stock"])
        self.assertFalse(line["enough_stock"])
        self.assertNotIn("available_quantity", line)
        self.assertEqual(self.update(item["id"], 2).status_code, 400)
        self.assertEqual(self.update(item["id"], 1).status_code, 200)
        self.category.is_active = False
        self.category.save()
        self.assertEqual(self.add().status_code, 404)
        self.assertEqual(self.update(item["id"], 1).status_code, 400)
        self.assertFalse(self.client.get("/api/cart/").json()["items"][0]["in_stock"])
        self.assertEqual(self.client.delete(f"/api/cart/items/{item['id']}/").status_code, 200)

    def test_product_form_and_badge_follow_cart(self):
        url = f"/products/{self.product.pk}/"
        self.assertContains(self.client.get(url), "Add to Cart")
        self.add(quantity=2)
        self.assertContains(self.client.get("/"), 'id="cart-badge">2</span>')
        self.assertContains(self.client.get("/cart/"), "Shopping cart")
        self.client.logout()
        self.assertNotContains(self.client.get(url), "Add to Cart")
        self.assertNotContains(self.client.get("/"), "cart-badge")
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get("/api/cart/").json()["item_count"], 2)

    def test_missing_fields_and_invalid_ids(self):
        for data in ({}, [], {"product_id": True}, {"product_id": 2**65}):
            response = self.client.post("/api/cart/items/", data, content_type="application/json")
            self.assertEqual(response.status_code, 400)
        self.assertEqual(self.client.delete(f"/api/cart/items/{2**65}/").status_code, 404)
        self.assertFalse(CartItem.objects.exists())

    def test_page_and_api_exclude_unavailable_products(self):
        for field in ({"is_active": False}, {"is_active": True, "quantity": 0}):
            with self.subTest(field=field):
                Product.objects.filter(pk=self.product.pk).update(**field)
                page = self.client.get(f"/products/{self.product.pk}/")
                if not field["is_active"]:
                    self.assertEqual(page.status_code, 404)
                else:
                    self.assertNotContains(page, "Add to Cart")
                self.assertEqual(self.add().status_code, 400 if field["is_active"] else 404)

    def test_customers_cannot_view_or_modify_another_cart(self):
        item = self.add().json()["items"][0]
        self.client.force_login(User.objects.create_user("omar", "omar@example.com"))
        self.assertEqual(self.client.get("/api/cart/").json()["items"], [])
        self.assertEqual(self.update(item["id"], 2).status_code, 404)
        self.assertEqual(self.client.delete(f"/api/cart/items/{item['id']}/").status_code, 404)
        self.assertEqual(self.add(quantity=2).status_code, 201)
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get("/api/cart/").json()["items"], [item])

    def test_customer_with_existing_cart_cannot_target_a_foreign_line(self):
        original_id = self.add().json()["items"][0]["id"]
        self.client.force_login(User.objects.create_user("second", "second@example.com"))
        own_id = self.add(quantity=2).json()["items"][0]["id"]
        self.assertNotEqual(original_id, own_id)
        self.assertEqual(self.update(original_id, 3).status_code, 404)
        self.assertEqual(self.client.delete(f"/api/cart/items/{original_id}/").status_code, 404)
        self.assertEqual(CartItem.objects.get(pk=original_id).quantity, 1)
        self.assertEqual(CartItem.objects.get(pk=own_id).quantity, 2)

    def test_only_customers_can_use_cart(self):
        self.client.logout()
        self.assertRedirects(self.client.get("/cart/"), "/login/?next=/cart/")
        self.assertEqual(self.client.get("/api/cart/").status_code, 403)
        self.assertEqual(self.add().status_code, 403)
        for role in (User.Role.MANAGER, User.Role.ADMIN):
            self.client.force_login(User.objects.create_user(role, f"{role}@example.com", role=role))
            self.assertEqual(self.client.get("/cart/").status_code, 403)
            self.assertEqual(self.client.get("/api/cart/").status_code, 403)
            self.assertEqual(self.add().status_code, 403)
        self.assertFalse(CartItem.objects.exists())

    def test_cart_page_provides_csrf_token_required_for_mutations(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.customer)
        self.assertContains(client.get("/cart/"), "csrfmiddlewaretoken")
        data = {"product_id": self.product.pk, "quantity": 1}
        url = "/api/cart/items/"
        self.assertEqual(client.post(url, data, content_type="application/json").status_code, 403)
        response = client.post(url, data, content_type="application/json",
                               HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)
        self.assertEqual(response.status_code, 201)

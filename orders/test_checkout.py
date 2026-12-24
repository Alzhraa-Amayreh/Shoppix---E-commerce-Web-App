from django.test import TestCase, override_settings

from accounts.models import User
from cart.models import CartItem
from products.models import Category, Product
from .models import Order


@override_settings(CHECKOUT_TAX_RATE="0.10", CHECKOUT_SHIPPING_FEE="2.00")
class CheckoutIntegrationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create_user("sara", "sara@example.com")
        cls.category = Category.objects.create(name="Stationery")
        cls.product = Product.objects.create(
            category=cls.category, name="Notebook", price="4.97", quantity=5)
        cls.line = CartItem.objects.create(user=cls.customer, product=cls.product, quantity=2)

    def setUp(self):
        self.client.force_login(self.customer)

    def test_checkout_page_links_to_api_and_cart(self):
        page = self.client.get("/checkout/")
        self.assertContains(page, "/api/checkout/")
        self.assertContains(page, 'href="/cart/"')

    def test_tax_is_rounded_once_on_subtotal_and_shipping_is_per_order(self):
        pen = Product.objects.create(category=self.category, name="Pen", price="0.11", quantity=3)
        CartItem.objects.create(user=self.customer, product=pen)
        response = self.client.get("/api/checkout/")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["item_count"], 3)
        self.assertEqual(len(data["items"]), 2)
        self.assertEqual(data["subtotal"], "10.05")
        self.assertEqual(data["tax"], "1.01")
        self.assertEqual(data["shipping_fee"], "2.00")
        self.assertEqual(data["total"], "13.06")

    def test_preview_uses_session_and_database_prices_without_changing_state(self):
        other = User.objects.create_user("omar", "omar@example.com")
        CartItem.objects.create(user=other, product=self.product, quantity=4)
        query = {"user_id": other.pk, "subtotal": "0.01", "tax": "0", "shipping_fee": "0"}
        data = self.client.get("/api/checkout/", query).json()
        self.assertEqual([item["id"] for item in data["items"]], [self.line.pk])
        self.assertEqual(data["total"], "12.93")
        self.assertFalse(Order.objects.exists())
        self.assertEqual(CartItem.objects.get(user=self.customer).quantity, 2)
        self.product.refresh_from_db()
        self.assertEqual(self.product.quantity, 5)

    def test_new_preview_reflects_changes_to_quantity_and_price(self):
        self.assertEqual(self.client.get("/api/checkout/").json()["total"], "12.93")
        url = f"/api/cart/items/{self.line.pk}/"
        changed = self.client.patch(url, {"quantity": 3}, content_type="application/json")
        self.assertEqual(changed.status_code, 200)
        Product.objects.filter(pk=self.product.pk).update(price="2.85")
        self.assertEqual(self.client.get("/api/checkout/").json()["total"], "11.41")

    def test_empty_cart_has_no_quote(self):
        self.line.delete()
        response = self.client.get("/api/checkout/")
        self.assertEqual(response.status_code, 400)
        self.assertTrue(response.json()["detail"])
        self.assertNotIn("total", response.json())

    def test_unavailable_items_block_checkout_and_stay_in_cart(self):
        for changes in ({"quantity": 1}, {"quantity": 5, "is_active": False}):
            with self.subTest(changes=changes):
                Product.objects.filter(pk=self.product.pk).update(**changes)
                response = self.client.get("/api/checkout/")
                self.assertEqual(response.status_code, 400)
                self.assertTrue(response.json()["detail"])
                self.assertEqual(CartItem.objects.get(pk=self.line.pk).quantity, 2)

    def test_only_customers_can_view_checkout(self):
        self.client.logout()
        self.assertRedirects(self.client.get("/checkout/"), "/login/?next=/checkout/")
        self.assertEqual(self.client.get("/api/checkout/").status_code, 403)
        for role in (User.Role.ADMIN, User.Role.MANAGER):
            with self.subTest(role=role):
                self.client.force_login(User.objects.create_user(role, f"{role}@example.com", role=role))
                self.assertEqual(self.client.get("/checkout/").status_code, 403)
                self.assertEqual(self.client.get("/api/checkout/").status_code, 403)

    def test_preview_endpoint_rejects_writes(self):
        self.assertEqual(self.client.post("/api/checkout/").status_code, 405)
        self.assertFalse(Order.objects.exists())

from decimal import Decimal
from unittest.mock import patch

from django.test import Client, TestCase, override_settings

from accounts.models import User
from cart.models import CartItem
from payments.models import Payment
from products.inventory import change_stock
from products.models import Category, Product
from .models import Order, OrderItem


@override_settings(CHECKOUT_TAX_RATE="0.10", CHECKOUT_SHIPPING_FEE="2.00")
class PlaceOrderTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create_user("sara", "sara@example.com")
        cls.product = Product.objects.create(
            name="Lamp", category=Category.objects.create(name="Home"), price="18.50", quantity=5)
        cls.line = CartItem.objects.create(user=cls.customer, product=cls.product, quantity=2)

    def setUp(self):
        self.client.force_login(self.customer)
        self.data = {
            "quote_id": self.client.get("/api/checkout/").json()["quote_id"],
            "shipping_address": "10 Market Street, Hebron",
            "payment_method": "COD",
        }

    def place(self, **fields):
        return self.client.post("/api/orders/", {**self.data, **fields}, content_type="application/json")

    def assert_rejected(self, **fields):
        self.assertIn(self.place(**fields).status_code, (400, 409))
        self.assertFalse(Order.objects.exists())
        self.assertFalse(Payment.objects.exists())

    def test_cod_saves_pending_order_with_prices_and_tracking(self):
        response = self.place()
        self.assertEqual(response.status_code, 201)
        order = Order.objects.get()
        self.assertEqual(response.json()["id"], order.pk)
        self.assertEqual(response.json()["tracking_url"], f"/orders/{order.pk}/")
        self.assertEqual(order.shipping_address, self.data["shipping_address"])
        self.assertEqual((order.status, order.payment.method, order.payment.status), ("Pending", "COD", "Pending"))
        self.assertEqual(order.total, Decimal("42.70"))
        line = order.items.get()
        self.assertEqual((line.product, line.quantity, line.unit_price), (self.product, 2, Decimal("18.50")))
        self.assertFalse(self.customer.cart_items.exists())
        self.product.refresh_from_db()
        self.assertEqual(self.product.quantity, 3)

    def test_ignores_client_identity_prices_and_payment_status(self):
        other = User.objects.create_user("omar", "omar@example.com")
        CartItem.objects.create(user=other, product=self.product, quantity=1)
        response = self.place(user_id=other.pk, total="0.01", payment_status="Success")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(Order.objects.get().user, self.customer)
        self.assertEqual(response.json()["total"], "42.70")
        self.assertEqual(response.json()["payment_status"], "Pending")
        self.assertEqual(other.cart_items.get().quantity, 1)

    def test_retry_does_not_charge_inventory_twice(self):
        self.assertEqual(self.place().status_code, 201)
        self.place()
        self.assertEqual(Order.objects.count(), 1)
        self.product.refresh_from_db()
        self.assertEqual(self.product.quantity, 3)

    def check_electronic_payment(self, method):
        response = self.place(payment_method=method)
        self.assertEqual(response.status_code, 201)
        repeated = self.place(payment_method=method)
        self.assertEqual(repeated.status_code, 200)
        self.assertEqual(repeated.json()["id"], response.json()["id"])
        order = Order.objects.get()
        self.assertEqual((order.status, order.payment.method, order.payment.status), ("Pending", method, "Pending"))
        self.assertEqual(self.customer.cart_items.get().quantity, 2)
        self.product.refresh_from_db()
        self.assertEqual(self.product.quantity, 5)

    def test_paypal_waits_for_confirmation(self):
        self.check_electronic_payment("PAYPAL")

    def test_card_waits_for_confirmation(self):
        self.check_electronic_payment("CARD")

    def test_fresh_cart_does_not_reuse_order_awaiting_cancellation(self):
        first = self.place(payment_method="PAYPAL").json()["id"]
        cancel = self.client.post(f"/api/orders/{first}/requests/",
                                  {"type": "Cancel", "reason": "Changed plans"},
                                  content_type="application/json")
        self.assertEqual(cancel.status_code, 201)
        self.assertEqual(self.place(payment_method="PAYPAL").status_code, 409)
        self.assertEqual(Order.objects.count(), 1)
        self.line.delete()
        CartItem.objects.create(user=self.customer, product=self.product, quantity=2)
        quote = self.client.get("/api/checkout/").json()["quote_id"]
        new = self.place(payment_method="PAYPAL", quote_id=quote)
        self.assertEqual(new.status_code, 201)
        self.assertNotEqual(new.json()["id"], first)
        retry = self.place(payment_method="PAYPAL", quote_id=quote)
        self.assertEqual(retry.json()["id"], new.json()["id"])
        self.assertEqual(Order.objects.count(), 2)
        self.assertEqual(Product.objects.get().quantity, 5)

    def test_rejects_blank_address_invalid_method_or_missing_quote(self):
        for fields in ({"shipping_address": "   "}, {"payment_method": "WIRE"}, {"quote_id": ""}):
            with self.subTest(fields=fields):
                self.assert_rejected(**fields)

    def test_empty_cart_cannot_be_placed(self):
        self.line.delete()
        self.assert_rejected()

    def test_changed_price_or_quantity_requires_new_preview(self):
        Product.objects.filter(pk=self.product.pk).update(price="20.00")
        self.assertEqual(self.place().status_code, 409)
        Product.objects.filter(pk=self.product.pk).update(price="18.50")
        self.customer.cart_items.update(quantity=1)
        self.assertEqual(self.place().status_code, 409)
        self.assertFalse(Order.objects.exists())

    def test_unavailable_or_insufficient_stock_keeps_the_cart(self):
        for changes in ({"quantity": 1}, {"quantity": 5, "is_active": False}):
            with self.subTest(changes=changes):
                Product.objects.filter(pk=self.product.pk).update(**changes)
                self.assert_rejected()
                self.assertEqual(self.customer.cart_items.get().quantity, 2)
                self.product.refresh_from_db()
                self.assertEqual(self.product.quantity, changes["quantity"])

    def test_stock_failure_rolls_back_the_entire_purchase(self):
        # Fail after a real stock update to check the outer transaction.
        def fail_after_update(*args, **kwargs):
            change_stock(*args, **kwargs)
            raise ValueError("Insufficient stock")

        with patch("orders.placement.change_stock", side_effect=fail_after_update) as update:
            self.assert_rejected()
            update.assert_called_once()
        self.assertFalse(OrderItem.objects.exists())
        self.assertEqual(self.customer.cart_items.get().quantity, 2)
        self.product.refresh_from_db()
        self.assertEqual(self.product.quantity, 5)

    def test_guest_and_staff_cannot_place_orders(self):
        self.client.logout()
        self.assertEqual(self.place().status_code, 403)
        for role in (User.Role.ADMIN, User.Role.MANAGER):
            self.client.force_login(User.objects.create_user(role, f"{role}@example.com", role=role))
            self.assertEqual(self.place().status_code, 403)
        self.assertFalse(Order.objects.exists())

    def test_checkout_requires_and_provides_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.customer)
        self.assertContains(client.get("/checkout/"), "csrfmiddlewaretoken")
        self.assertEqual(client.post("/api/orders/", self.data, content_type="application/json").status_code, 403)
        response = client.post("/api/orders/", self.data, content_type="application/json",
                               HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)
        self.assertEqual(response.status_code, 201)

    def test_mixed_cart_has_one_fee_and_deducts_each_quantity(self):
        # Insert rows in reverse product order to exercise the checkout lock order.
        pen = Product.objects.create(name="Pen", category=self.product.category, price="1.20", quantity=4)
        self.line.delete()
        CartItem.objects.create(user=self.customer, product=pen, quantity=3)
        CartItem.objects.create(user=self.customer, product=self.product, quantity=2)
        quote = self.client.get("/api/checkout/").json()
        response = self.place(quote_id=quote["quote_id"])
        self.assertEqual(response.status_code, 201)
        order = Order.objects.get()
        self.assertEqual(order.items.count(), 2)
        self.assertEqual((order.subtotal, order.tax, order.shipping_fee, order.total),
                         tuple(map(Decimal, ("40.60", "4.06", "2.00", "46.66"))))
        self.assertEqual(Product.objects.get(pk=pen.pk).quantity, 1)
        self.assertEqual(Product.objects.get(pk=self.product.pk).quantity, 3)

    def test_reusing_old_preview_cannot_consume_a_new_cart(self):
        self.line.delete()
        CartItem.objects.create(user=self.customer, product=self.product, quantity=2)
        self.assert_rejected()
        self.assertEqual(self.customer.cart_items.count(), 1)

    def test_missing_or_malformed_data_is_rejected(self):
        for body in ([], {}, {"shipping_address": 10, "payment_method": "COD",
                              "quote_id": self.data["quote_id"]}):
            response = self.client.post("/api/orders/", body, content_type="application/json")
            self.assertEqual(response.status_code, 400)
        self.assertFalse(Order.objects.exists())

import json
import os
from io import BytesIO
from unittest.mock import patch
from urllib.error import HTTPError

from django.test import Client, TestCase

from accounts.models import User
from cart.models import CartItem
from cart.services import snapshot
from orders.models import Order, OrderItem
from orders.placement import quote_id
from orders.pricing import calculate_totals
from orders.services import advance
from products.models import Category, Product
from .models import Payment


@patch.dict(os.environ, PAYPAL_SANDBOX_CLIENT_ID="test", PAYPAL_SANDBOX_CLIENT_SECRET="test-only")
class PaymentTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.buyer = User.objects.create_user("buyer", "buyer@example.test")
        cls.product = Product.objects.create(name="Lamp", category=Category.objects.create(name="Home"),
                                             price="10.00", quantity=4)
        cls.cart = CartItem.objects.create(product=cls.product, user=cls.buyer, quantity=2)
        cart = snapshot(cls.buyer)
        totals = calculate_totals(cart)
        cls.order = Order.objects.create(user=cls.buyer, shipping_address="City",
                                         checkout_quote=quote_id(cart, totals), **totals)
        OrderItem.objects.create(order=cls.order, quantity=2, product=cls.product, unit_price=10)
        cls.payment = Payment.objects.create(order=cls.order, method="PAYPAL")
        cls.url = f"/api/orders/{cls.order.pk}/payment/"

    def setUp(self):
        self.client.force_login(self.buyer)
        mock = patch("payments.paypal.urlopen")
        self.http = mock.start()
        self.addCleanup(mock.stop)

    def send(self, action, ref=None):
        return self.client.post(self.url, {"action": action, "provider_id": ref},
                                content_type="application/json")

    def gateway(self, result):
        def reply(data):
            return BytesIO(json.dumps(data).encode())
        self.http.side_effect = [reply({"access_token": "sandbox"}),
                                 result if isinstance(result, Exception) else reply(result)]

    def start(self):
        self.gateway({"id": "ORDER123"})
        response = self.send("start")
        self.assertEqual(response.json(), {"provider_id": "ORDER123", "status": "Pending"})
        request = self.http.call_args.args[0]
        unit = json.loads(request.data)["purchase_units"][0]
        self.assertEqual(unit["amount"], {"currency_code": "USD", "value": "24.00"})
        self.assertEqual(unit["custom_id"], str(self.order.pk))
        self.assertIn("api-m.sandbox.paypal.com", request.full_url)

    def receipt(self, currency="USD", value="24.00"):
        return {"id": "ORDER123", "status": "COMPLETED", "purchase_units": [{
            "custom_id": str(self.order.pk), "payments": {"captures": [
                {"status": "COMPLETED", "amount": {"currency_code": currency, "value": value}}
            ]}}]}

    def unchanged(self, status="Pending"):
        self.assertEqual(Payment.objects.get().status, status)
        self.assertEqual(Product.objects.get().quantity, 4)
        self.assertEqual(CartItem.objects.get().quantity, 2)

    def test_payment_and_capture_retries_only_debit_once(self):
        self.start()
        self.assertEqual(self.send("start").json()["provider_id"], "ORDER123")
        self.unchanged()
        self.gateway(self.receipt())
        for _ in range(2):
            self.assertEqual(self.send("capture", "ORDER123").json()["status"], "Success")
        self.assertEqual(self.http.call_count, 4)
        self.assertEqual(Product.objects.get().quantity, 2)
        self.assertFalse(CartItem.objects.exists())
        self.assertEqual(advance(self.order.pk, "Processing").status, "Processing")

    def test_card_declined_leaves_cart_unchanged_and_blocks_processing(self):
        Payment.objects.update(method="CARD")
        self.start()
        decline = BytesIO(b'{"details":[{"issue":"INSTRUMENT_DECLINED"}]}')
        self.gateway(HTTPError("sandbox", 422, "Declined", {}, decline))
        self.assertEqual(self.send("capture", "ORDER123").json()["status"], "Failed")
        self.unchanged("Failed")
        with self.assertRaises(ValueError):
            advance(self.order.pk, "Processing")

    def test_timeouts_are_retryable_and_keep_the_same_payment_reference(self):
        self.start()
        self.gateway(TimeoutError())
        self.assertEqual(self.send("capture", "ORDER123").status_code, 503)
        self.unchanged()
        self.assertEqual(Payment.objects.get().transaction_ref, "ORDER123")
        self.gateway(self.receipt())
        self.assertEqual(self.send("capture", "ORDER123").json()["status"], "Success")

    def test_unverified_or_mismatched_captures_never_confirm(self):
        self.start()
        cases = [{}, self.receipt("EUR"), self.receipt(value="0.01"),
                 {**self.receipt(), "id": "OTHER"}, {**self.receipt(), "status": "PENDING"}]
        for data in cases:
            self.gateway(data)
            self.assertEqual(self.send("capture", "ORDER123").status_code, 503)
            self.unchanged()

    def test_cannot_forge_result_or_switch_provider_reference(self):
        self.start()
        for action, ref in (("capture", "OTHER"), ("demo-approve", "ORDER123"), ("success", "ORDER123")):
            self.assertEqual(self.send(action, ref).status_code, 409)
        self.assertEqual(self.http.call_count, 2)
        self.unchanged()

    def test_cart_or_inventory_changes_block_capture(self):
        self.start()
        Product.objects.update(quantity=1)
        self.assertEqual(self.send("capture", "ORDER123").status_code, 409)
        Product.objects.update(quantity=4)
        CartItem.objects.update(quantity=3)
        self.assertEqual(self.send("capture", "ORDER123").status_code, 409)
        self.assertEqual(self.http.call_count, 2)
        self.assertEqual(CartItem.objects.get().quantity, 3)

    def test_owner_only_and_session_csrf_required(self):
        self.client.logout()
        self.assertEqual(self.send("start").status_code, 403)
        self.client.force_login(User.objects.create_user("other", "other@example.test"))
        self.assertEqual(self.send("start").status_code, 404)
        self.client.force_login(User.objects.create_user("admin", "admin@example.test", role="ADMIN"))
        self.assertEqual(self.send("start").status_code, 403)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.buyer)
        self.assertEqual(client.post(self.url, {"action": "start"}).status_code, 403)
        self.http.assert_not_called()

    def test_cod_is_excluded(self):
        Payment.objects.update(method="COD")
        self.assertEqual(self.send("start").status_code, 409)
        self.http.assert_not_called()

    def test_sandbox_page_has_no_secret_or_card_fields(self):
        page = self.client.get(f"/orders/{self.order.pk}/payment/")
        self.assertContains(page, "paypal.com/sdk/js")
        self.assertNotContains(page, "test-only")
        self.assertNotContains(page, "card_number")

    def test_simulation_requires_explicit_debug_mode(self):
        with patch.dict(os.environ, PAYPAL_SANDBOX_CLIENT_ID="", SHOPPIX_PAYMENT_DEMO="1"):
            with self.settings(DEBUG=False):
                self.assertEqual(self.send("start").status_code, 503)
            with self.settings(DEBUG=True):
                ref = self.send("start").json()["provider_id"]
                self.assertEqual(self.send("demo-approve", ref).json()["status"], "Success")
        self.http.assert_not_called()

    def test_customer_cannot_pay_an_order_after_it_is_cancelled(self):
        self.start()
        Order.objects.update(status="Cancelled")
        self.assertEqual(self.send("capture", "ORDER123").status_code, 409)
        self.assertEqual(self.http.call_count, 2)
        self.unchanged()
        page = self.client.get(f"/orders/{self.order.pk}/payment/")
        self.assertContains(page, "cancelled")
        self.assertNotContains(page, "paypal.com/sdk/js")

    def test_cancellation_after_provider_start_pauses_capture_until_rejected(self):
        self.start()
        req = self.order.requests.create(type="Cancel", reason="Wrong delivery address")
        for action in ("start", "capture"):
            result = self.send(action, "ORDER123")
            self.assertEqual(result.status_code, 409)
            self.assertIn("cancellation", result.json()["detail"])
        self.assertEqual(self.http.call_count, 2)
        self.unchanged()
        page = self.client.get(f"/orders/{self.order.pk}/payment/")
        self.assertContains(page, "Payment is paused")
        self.assertNotContains(page, "paypal.com/sdk/js")
        self.assertNotContains(self.client.get(f"/orders/{self.order.pk}/"), "Continue to payment")
        req.status = "Rejected"
        req.save(update_fields=["status"])
        self.gateway(self.receipt())
        self.assertEqual(self.send("capture", "ORDER123").json()["status"], "Success")
        self.assertEqual(Product.objects.get().quantity, 2)

    def test_rebuilt_cart_cannot_pay_an_old_order_from_an_open_tab(self):
        self.start()
        self.cart.delete()
        CartItem.objects.create(product=self.product, user=self.buyer, quantity=2)
        self.assertEqual(self.send("capture", "ORDER123").status_code, 409)
        self.assertEqual(self.http.call_count, 2)
        self.unchanged()

    def test_unlinked_legacy_payment_does_not_claim_current_cart(self):
        Order.objects.update(checkout_quote="")
        self.assertEqual(self.send("start").status_code, 409)
        self.assertContains(self.client.get(f"/orders/{self.order.pk}/payment/"), "Contact the store")
        self.http.assert_not_called()
        self.unchanged()

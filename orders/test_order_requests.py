from datetime import timedelta
from unittest.mock import patch

from django.db import IntegrityError, transaction
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from accounts.models import User
from products.models import Category, Product
from .models import Order, OrderRequest
from .order_requests import allowed_type
from .services import advance


class RequestPolicyTests(SimpleTestCase):
    def test_cancellation_only_before_shipping(self):
        for status in ("Pending", "Processing", "Packaging"):
            self.assertEqual(allowed_type(Order(status=status)), "Cancel")
        self.assertIsNone(allowed_type(Order(status="Shipping")))

    @override_settings(RETURN_WINDOW_DAYS=3)
    def test_return_window_counts_from_delivery_and_includes_exact_deadline(self):
        delivered = timezone.now()
        order = Order(status="Delivered", delivered_at=delivered)
        deadline = delivered + timedelta(days=3)
        self.assertEqual(allowed_type(order, at=deadline), "Return")
        self.assertIsNone(allowed_type(order, at=deadline + timedelta(seconds=1)))
        self.assertIsNone(allowed_type(order, at=delivered - timedelta(seconds=1)))
        self.assertIsNone(allowed_type(Order(status="Delivered")))


@override_settings(RETURN_WINDOW_DAYS=7)
class OrderRequestTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create_user("sara", "sara@example.com")
        cls.other = User.objects.create_user("omar", "omar@example.com")
        cls.order = Order.objects.create(user=cls.customer, shipping_address="Hebron",
                                         subtotal="10.00", tax="1.00", shipping_fee="2.00", total="13.00")
        cls.product = Product.objects.create(name="Pen", category=Category.objects.create(name="Office"),
                                             price="5.00", quantity=7)
        cls.order.items.create(product=cls.product, quantity=2, unit_price=cls.product.price)
        cls.url = f"/api/orders/{cls.order.pk}/requests/"

    def setUp(self):
        self.client.force_login(self.customer)

    def submit(self, kind="Cancel", reason="Wrong size", **extra):
        return self.client.post(self.url, {"type": kind, "reason": reason, **extra},
                                content_type="application/json")

    def test_submit_records_pending_without_deciding_or_changing_stock(self):
        result = self.submit(reason="  Moved away  ", status="Approved", order_id=999)
        self.assertEqual(result.status_code, 201)
        record = self.order.requests.get()
        self.assertEqual((record.reason, record.status), ("Moved away", "Pending"))
        self.assertIsNone(result.json()["allowed_type"])
        self.assertEqual(self.client.get(self.url).json()["requests"][0]["id"], record.pk)
        self.order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual((self.order.status, self.product.quantity), ("Pending", 7))

    def test_pending_is_unique_and_a_rejection_remains_in_history(self):
        self.assertEqual(self.submit().status_code, 201)
        self.assertEqual(self.submit().status_code, 409)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.order.requests.create(type="Cancel", reason="Duplicate")
        self.order.requests.update(status=OrderRequest.Status.REJECTED)
        self.assertEqual(self.submit().status_code, 201)
        self.assertEqual(self.order.requests.count(), 2)

    def test_shipping_blocks_cancel_even_after_eligible_preview(self):
        self.assertEqual(self.client.get(self.url).json()["allowed_type"], "Cancel")
        Order.objects.filter(pk=self.order.pk).update(status="Shipping")
        self.assertEqual(self.submit().status_code, 400)
        self.assertEqual(self.submit("Return").status_code, 400)
        self.assertFalse(OrderRequest.objects.exists())

    def test_old_purchase_becomes_returnable_at_delivery(self):
        delivered = timezone.now() - timedelta(days=6)
        Order.objects.filter(pk=self.order.pk).update(
            status="Shipping", created_at=delivered - timedelta(days=25))
        with patch("orders.services.timezone.now", return_value=delivered):
            advance(self.order.pk, "Delivered")
        self.order.refresh_from_db()
        self.assertEqual(self.order.delivered_at, delivered)
        self.assertEqual(self.submit().status_code, 400)
        self.assertEqual(self.submit("Return").status_code, 201)

    def test_late_return_is_rejected(self):
        Order.objects.filter(pk=self.order.pk).update(
            status="Delivered", delivered_at=timezone.now() - timedelta(days=8))
        self.assertIsNone(self.client.get(self.url).json()["allowed_type"])
        self.assertEqual(self.submit("Return").status_code, 400)
        self.assertFalse(OrderRequest.objects.exists())

    def test_rejects_wrong_request_type_or_invalid_reason(self):
        for kind, reason in (("Return", "Bad fit"), ("Refund", "Late"), ("Cancel", "  "),
                             ("Cancel", 1), ("Cancel", None)):
            self.assertEqual(self.submit(kind, reason).status_code, 400)
        self.assertEqual(self.client.post(self.url, [], content_type="application/json").status_code, 400)
        self.assertFalse(OrderRequest.objects.exists())

    def test_only_the_customer_can_view_or_submit_a_request(self):
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(self.submit().status_code, 404)
        self.client.logout()
        self.assertEqual(self.submit().status_code, 403)
        for role in ("ADMIN", "MANAGER"):
            self.client.force_login(User.objects.create_user(role, f"{role}@example.com", role=role))
            self.assertEqual(self.submit().status_code, 403)
            self.assertEqual(self.client.get("/api/orders/history/").status_code, 403)
        self.assertFalse(OrderRequest.objects.exists())

    def test_history_only_links_the_signed_in_customers_orders(self):
        self.assertContains(self.client.get("/profile/"), 'href="/orders/"')
        self.assertContains(self.client.get("/orders/"), "/api/orders/history/")
        history = self.client.get("/api/orders/history/").json()
        self.assertEqual([row["id"] for row in history], [self.order.pk])
        self.assertContains(self.client.get(history[0]["tracking_url"]), self.url)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get("/api/orders/history/").json(), [])

    def test_form_provides_csrf_and_endpoint_requires_it(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.customer)
        self.assertContains(client.get(f"/orders/{self.order.pk}/"), "csrfmiddlewaretoken")
        data = {"type": "Cancel", "reason": "Travel"}
        self.assertEqual(client.post(self.url, data, content_type="application/json").status_code, 403)
        response = client.post(self.url, data, content_type="application/json",
                               HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)
        self.assertEqual(response.status_code, 201)

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.core import mail
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from accounts.models import Notification, User
from payments.models import Payment
from products.inventory import change_stock
from products.models import Category, Product
from shipping.models import Shipment
from .models import Order, OrderItem, OrderRequest
from .request_decisions import stock_was_deducted
from .services import advance


class StockEligibilityTests(SimpleTestCase):
    def test_only_previously_deducted_stock_can_be_restored(self):
        self.assertFalse(stock_was_deducted(None))
        self.assertTrue(stock_was_deducted(SimpleNamespace(method="COD", status="Pending")))
        for method in ("CARD", "PAYPAL"):
            for status in ("Failed", "Pending", "Success"):
                payment = SimpleNamespace(method=method, status=status)
                self.assertEqual(stock_was_deducted(payment), status == "Success")


@override_settings(RETURN_WINDOW_DAYS=7, EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class DecisionTests(TestCase):
    queue = "/api/manage/order-requests/"

    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create_user("sara", "sara@example.com")
        cls.manager = User.objects.create_user("sam", "sam@example.com", role="MANAGER")
        cls.admin = User.objects.create_user("sami", "sami@example.com", role="ADMIN")
        cls.product = Product.objects.create(name="Lamp", category=Category.objects.create(name="Home"),
                                             price="5.00", quantity=10)

    def setUp(self):
        self.client.force_login(self.manager)

    def pending(self, kind="Cancel", method="COD", payment_status="Pending", status="Packaging"):
        now = timezone.now()
        if kind == "Return":
            status = "Delivered"
        order = Order.objects.create(
            user=self.customer, status=status, shipping_address="Hebron", subtotal=10, tax=1,
            shipping_fee=2, total=13, delivered_at=now if kind == "Return" else None,
        )
        OrderItem.objects.create(order=order, product=self.product, quantity=2, unit_price=5)
        Payment.objects.create(order=order, method=method, status=payment_status)
        return OrderRequest.objects.create(order=order, type=kind, reason="Changed my mind", created_at=now)

    def decide(self, entry, status="Approved", **extra):
        return self.client.patch(f"{self.queue}{entry.pk}/", {"status": status, **extra},
                                 content_type="application/json")

    def stock(self):
        self.product.refresh_from_db()
        return self.product.quantity

    def test_manager_can_review_customer_submission_and_cannot_decide_twice(self):
        entry = self.pending()
        queue = self.client.get(self.queue).json()
        self.assertEqual([r["id"] for r in queue], [entry.pk])
        self.assertEqual(queue[0]["reason"], entry.reason)
        self.assertEqual(queue[0]["items"], [{"name": "Lamp", "quantity": 2}])
        with self.captureOnCommitCallbacks(execute=True):
            result = self.decide(entry)
            self.assertEqual(result.status_code, 200)
            self.assertTrue(result.json()["stock_restored"])
            for action in ("Approved", "Rejected"):
                self.assertEqual(self.decide(entry, action).status_code, 409)
        self.assertEqual(self.stock(), 12)
        self.assertEqual(self.client.get(self.queue).json(), [])
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [self.customer.email])
        self.assertIn("approved", mail.outbox[0].body)
        self.assertTrue(Notification.objects.filter(user=self.customer, message=mail.outbox[0].body).exists())
        entry.refresh_from_db()
        self.assertEqual((entry.status, entry.order.status), ("Approved", "Cancelled"))
        self.assertIsNone(entry.order.next_status)
        self.assertEqual(entry.order.payment.status, "Pending")
        for stage in ("Shipping", "Pending", None):
            with self.assertRaises(ValueError):
                advance(entry.order_id, stage)

    def test_pending_cancellation_blocks_shipping_until_rejected(self):
        entry = self.pending()
        with self.assertRaises(ValueError):
            advance(entry.order_id, "Shipping")
        self.assertFalse(Shipment.objects.exists())
        with self.captureOnCommitCallbacks(execute=True):
            result = self.decide(entry, "Rejected")
        self.assertEqual(result.status_code, 200)
        self.assertEqual(self.stock(), 10)
        entry.refresh_from_db()
        self.assertEqual((entry.status, entry.order.status), ("Rejected", "Packaging"))
        self.assertIn("rejected", mail.outbox[0].body)
        self.assertEqual(advance(entry.order_id, "Shipping").status, "Shipping")

    def test_uncharged_online_cancellations_do_not_add_stock(self):
        for method, status in (("PAYPAL", "Pending"), ("CARD", "Failed")):
            entry = self.pending(method=method, payment_status=status, status="Pending")
            result = self.decide(entry)
            self.assertEqual(result.status_code, 200)
            self.assertFalse(result.json()["stock_restored"])
            self.assertEqual(result.json()["order_status"], "Cancelled")
            self.assertEqual(self.stock(), 10)
            self.assertEqual(Payment.objects.get(order=entry.order).status, status)

    def test_successful_online_order_restores_each_product_once_and_preserves_payment(self):
        entry = self.pending(method="PAYPAL", payment_status="Success")
        OrderItem.objects.create(order=entry.order, product=self.product, quantity=1, unit_price=5)
        with patch("orders.request_decisions.change_stock", wraps=change_stock) as update:
            self.assertEqual(self.decide(entry).status_code, 200)
            update.assert_called_once_with(self.product.pk, 3)
        self.assertEqual(self.stock(), 13)
        self.assertEqual(Payment.objects.get(order=entry.order).status, "Success")

    def test_admin_can_approve_resalable_return_submitted_within_window_even_if_review_is_later(self):
        self.client.force_login(self.admin)
        entry = self.pending("Return", payment_status="Success")
        Order.objects.filter(pk=entry.order_id).update(delivered_at=entry.created_at - timedelta(days=14))
        entry.created_at -= timedelta(days=7)
        entry.save(update_fields=["created_at"])
        self.assertTrue(self.client.get(self.queue).json()[0]["can_approve"])
        self.assertEqual(self.decide(entry, resale_approved=True).status_code, 200)
        entry.refresh_from_db()
        self.assertTrue(entry.resale_approved)
        self.assertEqual(entry.order.status, "Returned")
        self.assertIsNone(entry.order.next_status)
        self.assertEqual(self.stock(), 12)

    def test_return_approval_requires_explicit_inspection_and_can_skip_restock(self):
        entry = self.pending("Return", payment_status="Success")
        self.assertEqual(self.decide(entry).status_code, 400)
        self.assertEqual(self.decide(entry, resale_approved="false").status_code, 400)
        result = self.decide(entry, resale_approved=False)
        self.assertEqual(result.status_code, 200)
        self.assertFalse(result.json()["stock_restored"])
        self.assertEqual(self.stock(), 10)
        entry.refresh_from_db()
        self.assertIs(entry.resale_approved, False)
        self.assertEqual(entry.order.status, "Returned")

    def test_no_approval_for_shipped_cancellation_or_late_return(self):
        shipped = self.pending(status="Shipping")
        late = self.pending("Return", payment_status="Success")
        Order.objects.filter(pk=late.order_id).update(delivered_at=late.created_at - timedelta(days=8))
        self.assertEqual(self.decide(shipped).status_code, 409)
        self.assertEqual(self.decide(late, resale_approved=True).status_code, 409)
        self.assertEqual(self.stock(), 10)
        self.assertEqual(self.decide(late, "Rejected").json()["order_status"], "Delivered")

    def test_atomic_rollback_if_notification_fails(self):
        entry = self.pending()
        with patch("orders.request_decisions.notify_order", side_effect=RuntimeError("unavailable")):
            with self.assertRaises(RuntimeError):
                self.decide(entry)
        self.assertEqual(self.stock(), 10)
        entry.refresh_from_db()
        self.assertEqual((entry.status, entry.order.status), ("Pending", "Packaging"))

    def test_staff_only_and_csrf_protection(self):
        entry = self.pending()
        client = Client(enforce_csrf_checks=True)
        url = f"{self.queue}{entry.pk}/"
        for user in (None, self.customer):
            if user:
                client.force_login(user)
                self.assertEqual(client.get("/manage/orders/").status_code, 403)
            self.assertEqual(client.get(self.queue).status_code, 403)
            self.assertEqual(client.patch(url).status_code, 403)
        client.force_login(self.admin)
        self.assertContains(client.get("/manage/orders/"), self.queue)
        self.assertEqual(client.patch(url).status_code, 403)
        response = client.patch(url, {"status": "Rejected"}, content_type="application/json",
                                HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)
        self.assertEqual(response.status_code, 200)

    def test_malformed_or_missing_decisions_cannot_change_stock(self):
        entry = self.pending()
        self.assertEqual(self.decide(entry, "Pending").status_code, 400)
        self.assertEqual(self.client.get(f"{self.queue}{entry.pk}/").status_code, 405)
        self.assertEqual(self.client.patch(f"{self.queue}{2**66}/").status_code, 404)
        self.assertEqual(self.stock(), 10)

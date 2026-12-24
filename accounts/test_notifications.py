from unittest.mock import patch

from django.core import mail
from django.db import transaction
from django.test import Client, SimpleTestCase, TestCase, override_settings

from cart.models import CartItem
from orders.models import Order
from orders.services import advance
from payments.models import Payment
from products.inventory import change_stock
from products.models import Category, Product
from .models import Notification, User
from .notifications import confirms_order, notify_order


class ConfirmationRulesTests(SimpleTestCase):
    def test_cod_is_confirmed_at_checkout_only(self):
        self.assertTrue(confirms_order("COD", "Pending", True))
        self.assertFalse(confirms_order("COD", "Success", False))

    def test_electronic_payments_need_success(self):
        for method in ("CARD", "PAYPAL"):
            self.assertFalse(confirms_order(method, "Pending", True))
            self.assertFalse(confirms_order(method, "Failed", False))
            self.assertTrue(confirms_order(method, "Success", False))


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class OrderNotificationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create_user("sara", "sara@example.com")

    def order(self):
        return Order.objects.create(user=self.customer, shipping_address="Hebron",
                                    subtotal=10, tax=1, shipping_fee=2, total=13)

    def test_cod_checkout_saves_confirmation_and_emails_after_commit(self):
        product = Product.objects.create(name="Lamp", category=Category.objects.create(name="Home"),
                                         price="10.00", quantity=20)
        CartItem.objects.create(user=self.customer, product=product)
        self.client.force_login(self.customer)
        quote = self.client.get("/api/checkout/").json()
        with self.captureOnCommitCallbacks(execute=True):
            result = self.client.post("/api/orders/", {
                "quote_id": quote["quote_id"], "shipping_address": "Hebron", "payment_method": "COD",
            }, content_type="application/json")
            self.assertEqual(result.status_code, 201)
            self.assertEqual(len(mail.outbox), 0)
        notice = self.customer.notification_set.get()
        self.assertIn(f"Order #{result.json()['id']} is confirmed", notice.message)
        self.assertIn(result.json()["total"], notice.message)
        self.assertFalse(notice.is_read)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].body, notice.message)
        self.assertEqual(mail.outbox[0].to, [self.customer.email])

    def test_electronic_confirmation_is_sent_once_even_on_repeated_success(self):
        with self.captureOnCommitCallbacks(execute=True):
            payment = Payment.objects.create(order=self.order(), method="PAYPAL")
            self.assertFalse(Notification.objects.exists())
            payment.status = "Success"
            payment.save(update_fields=["status", "transaction_ref"])
            self.customer.notification_set.update(is_read=True)
            payment.save(update_fields=["status"])
        self.assertTrue(self.customer.notification_set.get().is_read)
        self.assertEqual(len(mail.outbox), 1)

    def test_failed_payment_and_invalid_transition_send_nothing(self):
        order = self.order()
        with self.captureOnCommitCallbacks(execute=True):
            payment = Payment.objects.create(order=order, method="CARD")
            payment.status = "Failed"
            payment.save(update_fields=["status"])
            with self.assertRaises(ValueError):
                advance(order.pk, "Processing")
        self.assertFalse(Notification.objects.exists())
        self.assertEqual(len(mail.outbox), 0)

    def test_one_update_per_stage_including_cod_delivery(self):
        order = self.order()
        with self.captureOnCommitCallbacks(execute=True):
            Payment.objects.create(order=order, method="COD")
            for stage in Order.FLOW[1:]:
                advance(order.pk, stage)
        messages = list(self.customer.notification_set.order_by("pk").values_list("message", flat=True))
        self.assertEqual(messages[1:], [f"Order #{order.pk} is now {stage}" for stage in Order.FLOW[1:]])
        self.assertEqual([email.body for email in mail.outbox], messages)

    def test_rolled_back_order_leaves_no_email_or_inbox_entry(self):
        with self.captureOnCommitCallbacks(execute=True):
            with transaction.atomic():
                Payment.objects.create(order=self.order(), method="COD")
                transaction.set_rollback(True)
        self.assertFalse(Notification.objects.exists())
        self.assertEqual(len(mail.outbox), 0)

    def test_email_outage_keeps_inbox_entry(self):
        with patch("accounts.notifications.send_mail", side_effect=OSError("offline")):
            with self.assertLogs(level="ERROR"), self.captureOnCommitCallbacks(execute=True):
                notify_order(self.order(), "Order received.")
        self.assertEqual(self.customer.notification_set.get().message, "Order received.")


class InboxTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create_user("sara", "sara@example.com")
        other = User.objects.create_user("omar", "omar@example.com")
        cls.private = Notification.objects.create(user=other, message="Other customer")
        cls.notice = Notification.objects.create(user=cls.customer, message="Your order is on its way.")

    def test_inbox_and_read_action_are_scoped_to_customer(self):
        self.client.force_login(self.customer)
        self.assertContains(self.client.get("/notifications/"), "/api/notifications/")
        page = self.client.get("/api/notifications/", {"user_id": self.private.user_id}).json()
        self.assertEqual([entry["id"] for entry in page["results"]], [self.notice.pk])
        self.assertEqual(self.client.patch(f"/api/notifications/{self.private.pk}/read/").status_code, 404)
        self.private.refresh_from_db()
        self.assertFalse(self.private.is_read)

    def test_newest_first_and_paged(self):
        self.client.force_login(self.customer)
        for i in range(20):
            Notification.objects.create(user=self.customer, message=f"Update {i}")
        page = self.client.get("/api/notifications/").json()
        self.assertEqual(page["count"], 21)
        self.assertEqual(page["results"][0]["message"], "Update 19")
        self.assertEqual(self.client.get(page["next"]).json()["results"][0]["id"], self.notice.pk)

    def test_read_requires_csrf_and_can_be_retried(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.customer)
        client.get("/notifications/")
        url = client.get("/api/notifications/").json()["results"][0]["read_url"]
        self.assertEqual(client.patch(url).status_code, 403)
        for _ in range(2):
            self.assertTrue(client.patch(url, HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value).json()["is_read"])
        self.notice.refresh_from_db()
        self.assertTrue(self.notice.is_read)

    def test_guest_and_manager_cannot_access_an_inbox(self):
        self.assertRedirects(self.client.get("/notifications/"), "/login/?next=/notifications/")
        for role in (None, "MANAGER"):
            if role:
                self.client.force_login(User.objects.create_user(role, f"{role}@example.com", role=role))
                self.assertEqual(self.client.get("/notifications/").status_code, 403)
            self.assertEqual(self.client.get("/api/notifications/").status_code, 403)
            self.assertEqual(self.client.patch(f"/api/notifications/{self.notice.pk}/read/").status_code, 403)


class StockAlertInboxTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user("admin", "admin@example.com", role=User.Role.ADMIN)
        cls.peer = User.objects.create_user("peer", "peer@example.com", role=User.Role.ADMIN)
        cls.customer = User.objects.create_user("customer", "customer@example.com")
        cls.update = Notification.objects.create(user=cls.customer, message="Order confirmed")
        product = Product.objects.create(name="Lamp", category=Category.objects.create(name="Home"),
                                         price="10.00", quantity=5, low_stock_threshold=5)
        change_stock(product.pk, -1)
        cls.alert = cls.admin.notification_set.get()

    def test_admin_can_open_real_stock_alert_from_navigation(self):
        self.client.force_login(self.admin)
        self.assertContains(self.client.get("/"), 'href="/notifications/">Stock alerts</a>')
        page = self.client.get("/notifications/")
        self.assertContains(page, 'href="/manage/products/"')
        self.assertContains(page, "/api/notifications/")
        inbox = self.client.get("/api/notifications/", {"user_id": self.customer.pk}).json()
        self.assertEqual(inbox["count"], 1)
        self.assertEqual(inbox["results"][0]["message"], "Low stock: Lamp (4)")
        self.assertEqual(inbox["results"][0]["id"], self.alert.pk)
        self.assertEqual(self.client.get("/api/cart/").status_code, 403)

    def test_inboxes_stay_private_across_roles_and_admins(self):
        for user, other_notice in ((self.admin, self.update), (self.customer, self.alert),
                                   (self.peer, self.alert)):
            self.client.force_login(user)
            results = self.client.get("/api/notifications/").json()["results"]
            self.assertNotIn(other_notice.pk, [row["id"] for row in results])
            self.assertEqual(self.client.patch(f"/api/notifications/{other_notice.pk}/read/").status_code, 404)
            other_notice.refresh_from_db()
            self.assertFalse(other_notice.is_read)

    def test_read_requires_csrf_and_only_marks_current_admin_copy(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin)
        client.get("/notifications/")
        url = client.get("/api/notifications/").json()["results"][0]["read_url"]
        self.assertEqual(client.patch(url).status_code, 403)
        self.assertEqual(client.patch(url, HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value).status_code, 200)
        self.alert.refresh_from_db()
        self.assertTrue(self.alert.is_read)
        self.assertFalse(self.peer.notification_set.get().is_read)

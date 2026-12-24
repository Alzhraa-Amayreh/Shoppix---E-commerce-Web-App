from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from . import lockout
from .models import User


# SCRUM-8: customer registration
class RegistrationTests(TestCase):
    data = {"full_name": "New User", "email": "new@x.com",
            "password": "Str0ng-pass-99", "confirm_password": "Str0ng-pass-99"}

    def test_registration_displays_and_saves_phone(self):
        self.assertContains(self.client.get("/register/"), 'type="tel"')
        phone = "+970 (59) 123-4567"
        response = self.client.post("/register/", {**self.data, "phone": phone})
        self.assertRedirects(response, "/login/")
        user = User.objects.get(email=self.data["email"])
        self.assertEqual((user.phone, user.role), (phone, User.Role.CUSTOMER))

    def test_missing_or_invalid_phone_prevents_registration(self):
        for phone in (None, "   ", "123", "059abc1234", "09)1234567", "1234567890123456"):
            with self.subTest(phone=phone):
                data = self.data if phone is None else {**self.data, "phone": phone}
                response = self.client.post("/register/", data)
                self.assertIn("phone", response.context["form"].errors)
                self.assertFalse(User.objects.exists())


# SCRUM-9: unit tests (no database)
class LockoutUnitTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_locks_after_five_failures_and_resets(self):
        key = lockout.make_key("A@x.com", "1.1.1.1")
        for _ in range(lockout.MAX_ATTEMPTS):
            self.assertFalse(lockout.is_locked(key))
            lockout.record_failure(key)
        self.assertTrue(lockout.is_locked(key))
        lockout.reset(key)
        self.assertFalse(lockout.is_locked(key))


# SCRUM-9: integration tests
class LoginTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user("sara", "sara@x.com", "Str0ng-pass-99")

    def login(self, password="Str0ng-pass-99"):
        return self.client.post("/api/auth/login/", {"email": "SARA@x.com", "password": password})

    def test_web_login_with_email_and_logout(self):
        response = self.client.post("/login/", {"username": "sara@x.com", "password": "Str0ng-pass-99"})
        self.assertRedirects(response, "/")
        self.client.post("/logout/")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_api_login_and_logout(self):
        self.assertEqual(self.login().status_code, 200)
        self.assertEqual(self.client.post("/api/auth/logout/").status_code, 204)
        self.assertEqual(self.client.post("/api/auth/logout/").status_code, 403)

    def test_wrong_password_is_rejected_then_locked(self):
        for _ in range(5):
            self.assertEqual(self.login("wrong").status_code, 400)
        self.assertContains(self.login(), "Too many failed attempts", status_code=400)

    def test_disabled_account_cannot_log_in(self):
        self.user.is_active = False
        self.user.save()
        self.assertEqual(self.login().status_code, 400)

    def test_registered_customer_can_log_in(self):  # SCRUM-8 + SCRUM-9
        data = {"full_name": "New User", "email": "new@x.com", "phone": "0599123456",
                "password": "Str0ng-pass-99", "confirm_password": "Str0ng-pass-99"}
        self.assertRedirects(self.client.post("/register/", data), "/login/")
        self.assertTrue(self.client.login(username="new@x.com", password="Str0ng-pass-99"))


# SCRUM-10: integration tests
class PasswordResetTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("sara", "sara@x.com", "Old-pass-12345")

    def confirm(self, password):
        return self.client.post("/api/auth/password-reset/confirm/", {
            "uid": urlsafe_base64_encode(force_bytes(self.user.pk)),
            "token": self.token, "password": password})

    def test_email_sent_only_for_existing_account(self):
        for email in ("sara@x.com", "nobody@x.com"):
            self.assertEqual(self.client.post("/api/auth/password-reset/", {"email": email}).status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("/reset/", mail.outbox[0].body)

    def test_web_request_sends_email(self):
        response = self.client.post("/password-reset/", {"email": "sara@x.com"})
        self.assertRedirects(response, "/password-reset/sent/")
        self.assertEqual(len(mail.outbox), 1)

    def test_token_changes_password_once(self):
        self.token = default_token_generator.make_token(self.user)
        self.assertEqual(self.confirm("123").status_code, 400)
        self.assertEqual(self.confirm("New-pass-67890").status_code, 200)
        self.assertEqual(self.confirm("Another-pass-111").status_code, 400)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("New-pass-67890"))


# SCRUM-11: integration tests
class ProfileTests(TestCase):
    def setUp(self):
        User.objects.create_user("other@x.com", "other@x.com", "Str0ng-pass-99")
        self.user = User.objects.create_user("sara@x.com", "sara@x.com", "Str0ng-pass-99", first_name="Sara")
        self.client.force_login(self.user)

    def patch(self, **data):
        return self.client.patch("/api/profile/", data, content_type="application/json")

    def test_update_details_but_not_role(self):
        self.assertEqual(self.patch(phone="0599000000", role="ADMIN").status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual((self.user.phone, self.user.role), ("0599000000", "CUSTOMER"))

    def test_email_change_needs_password(self):
        self.assertEqual(self.patch(email="new@x.com").status_code, 400)
        self.assertEqual(self.patch(email="new@x.com", current_password="Str0ng-pass-99").status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual((self.user.email, self.user.username), ("new@x.com", "new@x.com"))

    def test_duplicate_email_rejected(self):
        self.assertEqual(self.patch(email="OTHER@x.com").status_code, 400)

    def test_web_page_saves_changes(self):
        response = self.client.post("/profile/", {"first_name": "Lina", "last_name": "A",
                                                  "email": "sara@x.com", "phone": ""})
        self.assertRedirects(response, "/profile/")

    def test_login_required(self):
        self.client.logout()
        self.assertEqual(self.client.get("/api/profile/").status_code, 403)
        self.assertEqual(self.client.get("/profile/").status_code, 302)

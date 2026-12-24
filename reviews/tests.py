from django.db import IntegrityError, transaction
from django.test import Client, SimpleTestCase, TestCase
from rest_framework.exceptions import ValidationError

from accounts.models import User
from orders.models import Order, OrderItem
from products.models import Category, Product
from .models import Review
from .views import validate_review


class ReviewUnitTests(SimpleTestCase):
    def test_input_is_trimmed(self):
        self.assertEqual(validate_review({"order_id": 1, "rating": 5, "comment": " Great! "}),
                         (1, 5, "Great!"))

    def test_rejects_invalid_order_rating_or_comment(self):
        valid = {"order_id": 1, "rating": 3, "comment": "Okay"}
        for key, values in (("order_id", [None, 0, True, 2**63]),
                            ("rating", [0, 6, 4.5, True, "4"]),
                            ("comment", ["   ", None, "x" * 2001, 3])):
            for value in values:
                with self.subTest(key=key, value=value), self.assertRaises(ValidationError):
                    validate_review({**valid, key: value})


class ReviewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.buyer = User.objects.create_user("noor", "buyer@example.com")
        cls.category = Category.objects.create(name="Books")
        cls.product = Product.objects.create(category=cls.category, name="Django", price=10, quantity=0)
        cls.url = f"/api/products/{cls.product.pk}/reviews/"

    def purchase(self, status="Delivered", product=None):
        order = Order.objects.create(user=self.buyer, status=status, shipping_address="Home",
                                     subtotal=20, tax=2, shipping_fee=2, total=24)
        OrderItem.objects.create(order=order, product=product or self.product, quantity=2, unit_price=10)
        return order

    def setUp(self):
        self.order = self.purchase()
        self.client.force_login(self.buyer)
        self.data = {"order_id": self.order.pk, "rating": 5, "comment": " Excellent! "}

    def post(self, **fields):
        return self.client.post(self.url, {**self.data, **fields}, content_type="application/json")

    def test_delivered_product_review_is_public_without_buyer_details(self):
        self.assertEqual(self.client.get(self.url).json()["eligible_orders"], [self.order.pk])
        result = self.post(user_id=999)
        self.assertEqual(result.status_code, 201)
        self.assertEqual(Review.objects.get().user, self.buyer)
        self.assertEqual(result.json()["eligible_orders"], [])
        self.client.logout()
        response = self.client.get(self.url)
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertEqual(response.json(), {
            "results": [{"rating": 5, "comment": "Excellent!"}], "count": 1,
            "average": 5, "page": 1, "pages": 1, "eligible_orders": [],
        })

    def test_one_review_per_order_even_for_multiple_units(self):
        self.assertEqual(self.post().status_code, 201)
        self.assertEqual(self.post(rating=1).status_code, 400)
        second = self.purchase()
        result = self.post(order_id=second.pk, rating=2).json()
        self.assertEqual((result["count"], result["average"]), (2, 3.5))

    def test_database_rejects_duplicate_and_invalid_rating(self):
        data = dict(user=self.buyer, order=self.order, product=self.product, comment="Useful")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Review.objects.create(**data, rating=6)
        Review.objects.create(**data, rating=5)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Review.objects.create(**data, rating=4)

    def test_guest_staff_and_another_customer_cannot_post(self):
        self.client.logout()
        self.assertEqual(self.post().status_code, 403)
        for role in User.Role.values:
            self.client.force_login(User.objects.create_user(role, f"{role}@example.com", role=role))
            self.assertEqual(self.client.get(self.url).json()["eligible_orders"], [])
            self.assertEqual(self.post().status_code, 403)
        self.assertFalse(Review.objects.exists())

    def test_rechecks_product_and_delivery_at_submission(self):
        other = Product.objects.create(category=self.category, name="Python", price=10, quantity=5)
        self.assertEqual(self.post(order_id=self.purchase(product=other).pk).status_code, 403)
        for status in ("Pending", "Processing", "Packaging", "Shipping"):
            Order.objects.filter(pk=self.order.pk).update(status=status)
            self.assertEqual(self.post().status_code, 403)
        self.assertFalse(Review.objects.exists())

    def test_non_visible_products_cannot_be_read_or_reviewed(self):
        Category.objects.filter(pk=self.category.pk).update(is_active=False)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(self.post().status_code, 404)

    def test_paginated_list_uses_overall_rating(self):
        for i in range(11):
            Review.objects.create(order=self.purchase(), user=self.buyer,
                                  product=self.product, rating=1 if i == 0 else 5, comment="Nice")
        page = self.client.get(self.url, {"page": 2}).json()
        self.assertEqual((page["pages"], page["average"]), (2, 4.6))
        self.assertEqual(page["results"], [{"rating": 1, "comment": "Nice"}])

    def test_product_page_and_csrf_even_when_sold_out(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.buyer)
        page = client.get(f"/products/{self.product.pk}/")
        self.assertContains(page, self.url)
        self.assertContains(page, "js/reviews.js")
        self.assertEqual(client.post(self.url, self.data, content_type="application/json").status_code, 403)
        response = client.post(self.url, self.data, content_type="application/json",
                               HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)
        self.assertEqual(response.status_code, 201)

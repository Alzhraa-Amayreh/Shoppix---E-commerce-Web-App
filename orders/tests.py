from django.test import TestCase

from accounts.models import Notification, User
from products.inventory import change_stock
from products.models import Category, Product
from .models import Order
from .services import advance


class MyTasksTests(TestCase):
    def setUp(self):
        self.customer = User.objects.create_user("c", "c@x.com", "pass-12345")
        self.order = Order.objects.create(user=self.customer, shipping_address="A",
                                          subtotal=10, tax=1, shipping_fee=2, total=13)

    def test_cannot_skip_stage(self):
        with self.assertRaises(ValueError):
            advance(self.order.pk, "Shipping")

    def test_customer_cannot_manage_orders(self):
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get("/manage/orders/").status_code, 403)

    def test_cannot_see_other_customers_order(self):
        self.client.force_login(User.objects.create_user("d", "d@x.com", "pass-12345"))
        self.assertEqual(self.client.get(f"/orders/{self.order.pk}/").status_code, 404)

    def test_low_stock_alert(self):
        User.objects.create_user("a", "a@x.com", "pass-12345", role="ADMIN")
        product = Product.objects.create(category=Category.objects.create(name="C"), name="P",
                                         description="d", price=1, quantity=6)
        change_stock(product.pk, -2)
        self.assertEqual(Notification.objects.count(), 1)

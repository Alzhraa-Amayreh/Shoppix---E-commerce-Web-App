from decimal import Decimal

from django.test import SimpleTestCase, override_settings

from .pricing import CheckoutError, calculate_totals


@override_settings(CHECKOUT_TAX_RATE="0.10", CHECKOUT_SHIPPING_FEE="2.00")
class OrderTotalTests(SimpleTestCase):
    def quote(self, subtotal, *availability):
        # Only trusted snapshot fields are needed for the pricing rules.
        return calculate_totals({
            "subtotal": subtotal,
            "items": [{"enough_stock": available} for available in availability],
        })

    def test_shipping_is_charged_once_and_excluded_from_tax(self):
        self.assertEqual(self.quote("10.00", True, True), {
            "subtotal": Decimal("10.00"), "tax": Decimal("1.00"),
            "shipping_fee": Decimal("2.00"), "total": Decimal("13.00"),
        })

    def test_rounds_half_a_cent_up_on_the_subtotal(self):
        self.assertEqual(self.quote("0.05", True, True)["total"], Decimal("2.06"))
        self.assertEqual(self.quote("0.04", True)["tax"], Decimal("0.00"))

    def test_nonempty_cart_with_free_product_still_has_shipping(self):
        self.assertEqual(self.quote("0.00", True)["total"], Decimal("2.00"))

    @override_settings(CHECKOUT_TAX_RATE="0.075", CHECKOUT_SHIPPING_FEE="0.00")
    def test_can_configure_the_tax_rate_and_shipping(self):
        self.assertEqual(self.quote("10.00", True)["total"], Decimal("10.75"))

    def test_empty_or_unavailable_cart_cannot_be_quoted(self):
        with self.assertRaises(CheckoutError):
            self.quote("0.00")
        with self.assertRaises(CheckoutError):
            self.quote("10.00", True, False)

    def test_rejects_a_total_that_cannot_be_saved_on_an_order(self):
        with self.assertRaises(CheckoutError):
            self.quote("99999999.99", True)

import pytest
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


@pytest.mark.fast
class SaleCalculatorTests(TestCase):
    def setUp(self):
        self.url = reverse("pos:sale_calculator")
        self.user = get_user_model().objects.create_user(
            username="sale-calculator-user"
        )

    def test_requires_login_and_has_a_dashboard_link(self):
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.assertEqual(
            self.client.post(self.url, {"amount": "100", "other": "10"}).status_code,
            302,
        )
        self.client.force_login(self.user)
        self.assertContains(
            self.client.get(reverse("pos:dashboard")), f'href="{self.url}"'
        )
        self.assertContains(self.client.get(self.url), "Scientific calculator")

    def test_scientific_tab_and_legacy_url_share_navigation(self):
        self.client.force_login(self.user)
        for url in (reverse("pos:calculator"), f"{self.url}?mode=scientific"):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.context["mode"], "scientific")
                self.assertContains(response, "calc-screen")
                self.assertContains(response, "js/calculator.js")
                for key in ("sale", "retail", "discount", "scientific"):
                    self.assertContains(response, f"{self.url}?mode={key}")
        response = self.client.get(self.url)
        self.assertNotContains(response, "calc-screen")
        self.assertNotContains(response, "js/calculator.js")

    def calculate(self, mode, amount, other):
        self.client.force_login(self.user)
        return self.client.post(
            f"{self.url}?mode={mode}", {"amount": amount, "other": other}
        )

    def test_all_modes_via_pos_view(self):
        cases = [
            ("sale", "$1,200.00", "25%", "Sale price", "$900.00"),
            ("retail", "900", "25", "Estimated original retail price", "$1,200.00"),
            ("sale", "240", "7.50%", "Sale price", "$222.00"),
            ("discount", "1,200", "900", "Discount", "25.00%"),
            ("discount", "900", "990", "Price increase", "10.00%"),
            ("sale", "100", "100", "Sale price", "$0.00"),
            ("sale", "50", "0", "Sale price", "$50.00"),
            ("sale", "0.05", "50", "Sale price", "$0.03"),
            ("discount", "100", "100", "Discount", "0.00%"),
        ]
        for mode, amount, other, label, value in cases:
            with self.subTest(mode=mode, amount=amount, other=other):
                response = self.calculate(mode, amount, other)
                self.assertContains(response, 'role="status"')
                self.assertEqual(response.context["result"][:2], (label, value))

    def test_sale_calculator_shows_percentage_as_savings(self):
        response = self.calculate("sale", "240", "7.50%")
        self.assertEqual(
            response.context["result"], ("Sale price", "$222.00", "You save $18.00.")
        )

    def test_old_percent_mode_uses_sale_calculator(self):
        self.client.force_login(self.user)
        response = self.client.get(f"{self.url}?mode=percent")
        self.assertEqual(response.context["mode"], "sale")
        self.assertNotContains(response, "Find percent of an amount")
        self.assertNotContains(response, 'href="?mode=percent"')
        response = self.calculate("percent", "240", "7.50")
        self.assertEqual(
            response.context["result"], ("Sale price", "$222.00", "You save $18.00.")
        )

    def test_bad_numbers_and_undefined_values_never_show_a_result(self):
        cases = {
            ("retail", "0", "100"): "cannot tell you the original retail price",
            ("discount", "0", "1"): "retail price greater than zero",
            ("sale", "100", "101"): "less than or equal to 100",
            ("sale", "-1", "10"): "non-negative number",
            ("sale", "12,34", "10"): "non-negative number",
            ("sale", "NaN", "10"): "non-negative number",
            ("sale", "1E100", "10"): "non-negative number",
            ("sale", "40.005", "10"): "no more than 2 decimal places",
            ("sale", "", "10"): "This field is required",
        }
        for (mode, amount, other), message in cases.items():
            with self.subTest(mode=mode, amount=amount, other=other):
                response = self.calculate(mode, amount, other)
                self.assertContains(response, message)
                self.assertIsNone(response.context["result"])

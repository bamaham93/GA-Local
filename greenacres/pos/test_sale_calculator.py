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
        self.assertNotContains(
            self.client.get(reverse("pos:dashboard")),
            f'href="{reverse("pos:calculator")}"',
        )
        self.assertContains(self.client.get(self.url), "Sale Price Calculator")

    def test_calculator_tabs_and_default(self):
        self.client.force_login(self.user)
        scientific_url = reverse("pos:calculator")
        sale = self.client.get(self.url)
        self.assertContains(sale, f'href="{self.url}" class="nav-link active"')
        self.assertContains(sale, f'href="{scientific_url}" class="nav-link"')
        self.assertEqual(sale.context["mode"], "sale")
        scientific = self.client.get(scientific_url)
        self.assertContains(
            scientific, f'href="{scientific_url}" class="nav-link active"'
        )
        self.assertContains(scientific, f'href="{self.url}" class="nav-link"')
        self.assertContains(scientific, 'id="calc-screen"')

    def test_percentage_mode_is_covered_by_sale_savings(self):
        self.client.force_login(self.user)
        response = self.client.get(f"{self.url}?mode=percent")
        self.assertEqual(response.context["mode"], "sale")
        self.assertNotContains(response, "?mode=percent")
        self.assertEqual(
            [key for key, _ in response.context["modes"]],
            ["sale", "retail", "discount"],
        )
        response = self.calculate("sale", "240", "7.50%")
        self.assertEqual(
            response.context["result"], ("Sale price", "$222.00", "You save $18.00.")
        )

    def calculate(self, mode, amount, other):
        self.client.force_login(self.user)
        return self.client.post(
            f"{self.url}?mode={mode}", {"amount": amount, "other": other}
        )

    def test_all_modes_via_pos_view(self):
        cases = [
            ("sale", "$1,200.00", "25%", "Sale price", "$900.00"),
            ("retail", "900", "25", "Estimated original retail price", "$1,200.00"),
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

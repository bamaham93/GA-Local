from django.test import TestCase
from django.urls import reverse


class PosDashboardTests(TestCase):
    def test_dashboard_ok(self):
        response = self.client.get(reverse("pos:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Shed Calculator")
        self.assertContains(response, "Delivery Calculator")

    def test_delivery_calculator_ok(self):
        response = self.client.get(reverse("pos:delivery_calculator"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "ZIP Code Lookup")
        self.assertContains(response, "zip-input")

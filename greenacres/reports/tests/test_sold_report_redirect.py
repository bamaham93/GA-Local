from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


class SoldReportRedirectTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.user = User.objects.create_user(username="redirect_tester", password="pw")

    def setUp(self):
        self.client.force_login(self.user)

    def test_sold_report_redirects_to_inventory_explorer_with_sold_scope(self):
        response = self.client.get(reverse("sold_shed_report"), follow=False)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/reports/explorer/?scope=sold")

    def test_sold_report_preserves_year_and_month_query_params(self):
        response = self.client.get(
            reverse("sold_shed_report"),
            {"year": "2024", "month": "2", "style": "garages"},
            follow=False,
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn("scope=sold", response.headers["Location"])
        self.assertIn("year=2024", response.headers["Location"])
        self.assertIn("month=2", response.headers["Location"])
        self.assertIn("style=garages", response.headers["Location"])

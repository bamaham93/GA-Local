# reports/tests/test_report_filters.py
from datetime import date

from django.contrib.auth import get_user_model
from django.test import Client, TestCase

from inventory.models import Shed


class SoldReportFilterTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username="inv_admin", password="pw")
        self.client = Client()
        self.client.force_login(self.user)

        # Sold sheds (one without pickup_date)
        Shed.objects.create(
            serial="SOLD0", width=10, length=12, style="M", status="sold"
        )
        Shed.objects.create(
            serial="SOLD1",
            width=10,
            length=12,
            style="M",
            status="sold",
            pickup_date=date(2023, 6, 15),
        )
        Shed.objects.create(
            serial="SOLD2",
            width=12,
            length=12,
            style="CC",
            status="sold",
            pickup_date=date(2024, 2, 10),
        )
        Shed.objects.create(
            serial="SOLD3",
            width=12,
            length=16,
            style="DBarn",
            status="sold",
            pickup_date=date(2024, 2, 20),
        )

        # Non-sold sheds (should never show up)
        Shed.objects.create(
            serial="INV1",
            width=12,
            length=16,
            style="DBarn",
            status="inv",
            pickup_date=date(2024, 2, 20),
        )
        Shed.objects.create(
            serial="ORD1",
            width=12,
            length=16,
            style="DBarn",
            status="ordd",
            pickup_date=date(2024, 2, 20),
        )
        Shed.objects.create(
            serial="WISH1",
            width=12,
            length=16,
            style="DBarn",
            status="wl",
            pickup_date=date(2024, 2, 20),
        )

    def _get_html(self, params=None):
        resp = self.client.get("/reports/sold/", params or {}, follow=True)
        self.assertEqual(resp.status_code, 200)
        return resp.content.decode("utf-8")

    def _assert_present(self, html, serials):
        for s in serials:
            self.assertIn(s, html, msg=f"Expected to find {s} in sold report HTML.")

    def _assert_absent(self, html, serials):
        for s in serials:
            self.assertNotIn(
                s, html, msg=f"Did not expect to find {s} in sold report HTML."
            )

    def test_default_lists_all_sold_and_excludes_non_sold(self):
        html = self._get_html()
        self._assert_present(html, ["SOLD0", "SOLD1", "SOLD2", "SOLD3"])
        self._assert_absent(html, ["INV1", "ORD1", "WISH1"])

    def test_filter_by_year(self):
        html = self._get_html({"year": "2024"})
        self._assert_present(html, ["SOLD2", "SOLD3"])
        self._assert_absent(html, ["SOLD0", "SOLD1", "INV1", "ORD1", "WISH1"])

    def test_filter_by_month(self):
        html = self._get_html({"month": "2"})
        # Any sold shed in month=2 (any year)
        self._assert_present(html, ["SOLD2", "SOLD3"])
        self._assert_absent(html, ["SOLD0", "SOLD1", "INV1", "ORD1", "WISH1"])

    def test_filter_by_year_and_month(self):
        html = self._get_html({"year": "2024", "month": "2"})
        self._assert_present(html, ["SOLD2", "SOLD3"])
        self._assert_absent(html, ["SOLD0", "SOLD1", "INV1", "ORD1", "WISH1"])

    def test_invalid_numeric_inputs_are_ignored(self):
        # Invalid inputs should behave like the default (no date filtering)
        html = self._get_html({"year": "taco", "month": "13"})
        self._assert_present(html, ["SOLD0", "SOLD1", "SOLD2", "SOLD3"])
        self._assert_absent(html, ["INV1", "ORD1", "WISH1"])

    def test_never_includes_non_sold(self):
        html = self._get_html({"year": "2024", "month": "2"})
        self._assert_absent(html, ["INV1", "ORD1", "WISH1"])

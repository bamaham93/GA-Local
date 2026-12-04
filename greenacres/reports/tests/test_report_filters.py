# reports/tests/test_report_filters.py
from datetime import date

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone
from inventory.models import Shed, ShedStatusLog


class SoldReportFilterTests(TestCase):
    """
    Tests for the sold-report/inventory-explorer filtering behaviour.

    sold_shed_report redirects to the explorer; actual shed data is served by
    inventory_explorer_data (JSON) and filtered client-side.  These tests
    verify that the JSON endpoint returns the correct data for each filtering
    scenario so the client-side filter logic has the right inputs.
    """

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
        Shed.objects.create(
            serial="SOLD_GARAGE",
            width=12,
            length=20,
            style=Shed.Style.A_FRAME_GARAGE,
            status="sold",
            pickup_date=date(2024, 3, 1),
        )

        # Non-sold sheds (should never appear in sold-scope JSON results)
        Shed.objects.create(
            serial="INV1",
            width=12,
            length=16,
            style="DBarn",
            status="inv",
            website_url="https://www.greenacresoutdoor.com/sheds/inv1/",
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

    def _get_json_sheds(self):
        resp = self.client.get(reverse("inventory_explorer_data"))
        self.assertEqual(resp.status_code, 200)
        return resp.json()["sheds"]

    def _sold_sheds(self, all_sheds):
        return {s["serial"]: s for s in all_sheds if s["status"] == "sold"}

    def _non_sold_serials(self, all_sheds):
        return {s["serial"] for s in all_sheds if s["status"] not in ("sold",)}

    def test_default_lists_all_sold_and_excludes_wishlist(self):
        """JSON includes all sold sheds and excludes wishlist (wl) sheds."""
        sheds = self._get_json_sheds()
        serials = {s["serial"] for s in sheds}

        for s in ("SOLD0", "SOLD1", "SOLD2", "SOLD3", "SOLD_GARAGE"):
            self.assertIn(s, serials)

        # Wishlist sheds must not appear
        self.assertNotIn("WISH1", serials)

        # Inventory and ordered sheds are present (needed for those scopes)
        self.assertIn("INV1", serials)
        self.assertIn("ORD1", serials)

    def test_sold_garage_data_exposes_garage_flag_for_client_filtering(self):
        sheds = self._get_json_sheds()
        sold = self._sold_sheds(sheds)

        self.assertTrue(sold["SOLD_GARAGE"]["is_garage"])
        self.assertFalse(sold["SOLD3"]["is_garage"])

    def test_inventory_sheds_include_website_url_when_available(self):
        """JSON includes stored website URLs for client-side result links."""
        sheds = self._get_json_sheds()
        by_serial = {s["serial"]: s for s in sheds}

        self.assertEqual(
            by_serial["INV1"]["website_url"],
            "https://www.greenacresoutdoor.com/sheds/inv1/",
        )
        self.assertEqual(by_serial["ORD1"]["website_url"], "")

    def test_sold_sheds_have_pickup_year_and_month_for_client_filtering(self):
        """Sold sheds expose pickup_year/pickup_month so the client can filter."""
        sheds = self._get_json_sheds()
        sold = self._sold_sheds(sheds)

        # SOLD2: 2024-02-10
        self.assertEqual(sold["SOLD2"]["pickup_year"], 2024)
        self.assertEqual(sold["SOLD2"]["pickup_month"], 2)

        # SOLD3: 2024-02-20
        self.assertEqual(sold["SOLD3"]["pickup_year"], 2024)
        self.assertEqual(sold["SOLD3"]["pickup_month"], 2)

        # SOLD1: 2023-06-15
        self.assertEqual(sold["SOLD1"]["pickup_year"], 2023)
        self.assertEqual(sold["SOLD1"]["pickup_month"], 6)

    def test_sold_sheds_include_date_marked_sold(self):
        """Sold sheds expose the local date of their latest SOLD transition."""
        shed = Shed.objects.get(serial="SOLD2")
        log = ShedStatusLog.objects.create(
            shed=shed,
            changed_by=self.user,
            old_status=Shed.Status.INVENTORY,
            new_status=Shed.Status.SOLD,
        )

        sheds = self._get_json_sheds()
        sold = self._sold_sheds(sheds)

        self.assertEqual(
            sold["SOLD2"]["sold_date"],
            timezone.localdate(log.timestamp).isoformat(),
        )
        self.assertIsNone(sold["SOLD0"]["sold_date"])

    def test_filter_by_year_data_present(self):
        """Sold sheds for a given year have the correct pickup_year value."""
        sheds = self._get_json_sheds()
        year_2024 = [
            s for s in sheds
            if s["status"] == "sold" and s.get("pickup_year") == 2024
        ]
        serials = {s["serial"] for s in year_2024}
        self.assertIn("SOLD2", serials)
        self.assertIn("SOLD3", serials)
        self.assertNotIn("SOLD1", serials)

    def test_filter_by_month_data_present(self):
        """Sold sheds for a given month have the correct pickup_month value."""
        sheds = self._get_json_sheds()
        month_2 = [
            s for s in sheds
            if s["status"] == "sold" and s.get("pickup_month") == 2
        ]
        serials = {s["serial"] for s in month_2}
        self.assertIn("SOLD2", serials)
        self.assertIn("SOLD3", serials)
        self.assertNotIn("SOLD1", serials)

    def test_never_includes_wishlist(self):
        """Wishlist sheds are never returned by the JSON endpoint."""
        sheds = self._get_json_sheds()
        serials = {s["serial"] for s in sheds}
        self.assertNotIn("WISH1", serials)

    def test_sold_sheds_with_customer_codes_display(self):
        """Sold sheds include customer_code in JSON for display."""
        Shed.objects.create(
            serial="SOLD_CUST",
            width=10,
            length=12,
            style="M",
            status=Shed.Status.SOLD,
            customer_code="ABC123",
            pickup_date=date(2024, 1, 10),
        )
        sheds = self._get_json_sheds()
        sold = self._sold_sheds(sheds)
        self.assertIn("SOLD_CUST", sold)
        self.assertEqual(sold["SOLD_CUST"]["customer_code"], "ABC123")

    def test_sold_sheds_without_customer_code_still_present(self):
        """Sold sheds without a customer code appear in JSON with empty string."""
        sheds = self._get_json_sheds()
        sold = self._sold_sheds(sheds)
        self.assertIn("SOLD0", sold)
        self.assertIn("customer_code", sold["SOLD0"])

    def test_null_pickup_date_handling(self):
        """Shed with no pickup_date has null pickup_date/year/month in JSON."""
        sheds = self._get_json_sheds()
        sold = self._sold_sheds(sheds)
        self.assertIn("SOLD0", sold)
        self.assertIsNone(sold["SOLD0"]["pickup_date"])
        self.assertIsNone(sold["SOLD0"]["pickup_year"])
        self.assertIsNone(sold["SOLD0"]["pickup_month"])

    def test_sold_report_redirect_still_works(self):
        """sold_shed_report still redirects to the explorer with sold scope."""
        resp = self.client.get("/reports/sold/", follow=False)
        self.assertEqual(resp.status_code, 302)
        self.assertIn("scope=sold", resp.headers["Location"])

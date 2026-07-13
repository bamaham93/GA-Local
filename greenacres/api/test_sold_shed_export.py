"""Tests for the sold-shed JSON download endpoint."""

from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from inventory.models import Shed


class SoldShedExportTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(
            username="sold-export-user", password="testpass"
        )
        self.client.force_login(user)
        today = date.today()

        Shed.objects.create(
            serial="RECENT-SOLD",
            width="10",
            length="12",
            style="M",
            status=Shed.Status.SOLD,
            order_date=today - timedelta(days=30),
        )
        Shed.objects.create(
            serial="OLD-SOLD",
            width="10",
            length="12",
            style="M",
            status=Shed.Status.SOLD,
            order_date=today - timedelta(days=240),
        )
        Shed.objects.create(
            serial="RECENT-INVENTORY",
            width="10",
            length="12",
            style="M",
            status=Shed.Status.INVENTORY,
            order_date=today - timedelta(days=30),
        )

    def test_default_download_contains_only_recent_sold_sheds(self):
        response = self.client.get(reverse("shed-sold-export"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/json")
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertIn("sold-sheds-last-six-months", response["Content-Disposition"])
        self.assertEqual(
            [shed["serial"] for shed in response.json()], ["RECENT-SOLD"]
        )

    def test_all_download_includes_old_sold_sheds_without_pagination(self):
        response = self.client.get(
            reverse("shed-sold-export"), {"include_old": "true"}
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("sold-sheds-all", response["Content-Disposition"])
        self.assertEqual(
            {shed["serial"] for shed in response.json()},
            {"RECENT-SOLD", "OLD-SOLD"},
        )

    def test_download_requires_login(self):
        self.client.logout()

        response = self.client.get(reverse("shed-sold-export"))

        self.assertIn(response.status_code, (401, 403))


class SoldShedDownloadButtonTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(
            username="sold-page-user", password="testpass"
        )
        self.client.force_login(user)

    def test_explorer_has_sold_shed_download_choices(self):
        response = self.client.get(reverse("inventory_explorer"), {"scope": "sold"})

        self.assertContains(response, "Download JSON")
        self.assertContains(response, "Last 6 Months")
        self.assertContains(response, "All Sold Sheds")
        self.assertContains(response, reverse("shed-sold-export"))

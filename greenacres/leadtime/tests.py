from datetime import date

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse

from .models import LeadTime, Manufacturer


class ManufacturerModelTest(TestCase):
    def setUp(self):
        self.manufacturer, _ = Manufacturer.objects.get_or_create(
            code="COULAN",
            defaults={
                "name": "Country Lane",
                "description": "Lead times for gazebos, pavilions, and pergolas.",
            },
        )

    def test_manufacturer_str(self):
        self.assertEqual(str(self.manufacturer), "Country Lane")

    def test_manufacturer_fields(self):
        self.assertEqual(self.manufacturer.code, "COULAN")
        self.assertEqual(
            self.manufacturer.description,
            "Lead times for gazebos, pavilions, and pergolas.",
        )
        self.assertTrue(self.manufacturer.active)

    def test_king_casual_seed_is_inactive(self):
        self.assertFalse(Manufacturer.objects.get(code="KINCAS").active)

    def test_lead_time_links_to_manufacturer(self):
        lt = LeadTime.objects.create(
            manufacturer=self.manufacturer,
            product_line="Gazebos",
            leadtime_units="wks",
            lead_time="6",
        )
        self.assertEqual(lt.manufacturer, self.manufacturer)
        self.assertIn("Country Lane", str(lt))

    def test_lead_time_str(self):
        lt = LeadTime.objects.create(
            manufacturer=self.manufacturer,
            product_line="Pergolas",
            leadtime_units="wks",
            lead_time="4",
        )
        self.assertEqual(str(lt), "Country Lane Pergolas Lead Time")


class LeadTimeIndexTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="leadtime-user", password="pw"
        )
        self.client.force_login(self.user)
        self.active = Manufacturer.objects.create(code="ACTIVE", name="Active Vendor")
        self.inactive = Manufacturer.objects.create(
            code="INACTIVE", name="Inactive Vendor", active=False
        )
        LeadTime.objects.create(
            manufacturer=self.active,
            product_line="Furniture",
            leadtime_units="wks",
            lead_time="4",
        )
        LeadTime.objects.create(
            manufacturer=self.inactive,
            product_line="Furniture",
            leadtime_units="wks",
            lead_time="8",
        )

        self.shed = Manufacturer.objects.create(
            code="TESTSHED", name="Lantz Structures", category="sheds"
        )
        self.shade = Manufacturer.objects.create(
            code="TESTSHADE", name="Country Lane", category="shade-structures"
        )
        self.misc = Manufacturer.objects.create(
            code="TESTMISC", name="Zook's Brothers", category="misc"
        )
        for manufacturer in (self.shed, self.shade, self.misc):
            LeadTime.objects.create(
                manufacturer=manufacturer,
                product_line="Standard",
                leadtime_units="wks",
                lead_time="6",
            )

    def test_index_hides_inactive_vendor_lead_times(self):
        response = self.client.get(reverse("leadtime_index"))

        self.assertContains(response, "Active Vendor")
        self.assertNotContains(response, "Inactive Vendor")

    def test_index_groups_manufacturers_into_category_accordions(self):
        response = self.client.get(reverse("leadtime_index"))

        self.assertContains(response, 'id="collapse-furniture"')
        self.assertContains(response, 'id="collapse-sheds"')
        self.assertContains(response, 'id="collapse-shade-structures"')
        self.assertContains(response, 'id="collapse-misc"')
        self.assertContains(response, "Lantz Structures")
        self.assertContains(response, "Country Lane")
        self.assertContains(response, "Zook&#x27;s Brothers")

    def test_index_shows_best_and_longest_estimates_in_category_header(self):
        LeadTime.objects.create(
            manufacturer=self.active,
            product_line="Fast line",
            leadtime_units="wks",
            lead_time="2-3",
        )

        response = self.client.get(reverse("leadtime_index"))

        self.assertContains(response, "Best: 2-3 Weeks — Active Vendor")
        self.assertContains(response, "Longest: 4 Weeks — Active Vendor")

    def test_next_order_dates_are_hidden_from_non_management_users(self):
        Manufacturer.objects.create(
            code="SCHEDULED",
            name="Scheduled Vendor",
            next_order_date=date(2026, 12, 1),
            order_interval_amount=2,
            order_interval_unit="weeks",
        )

        response = self.client.get(reverse("leadtime_index"))

        self.assertNotContains(response, "Next Order Dates")

    def test_management_can_update_next_order_date(self):
        management_group = Group.objects.create(name="Management")
        self.user.groups.add(management_group)
        manufacturer = Manufacturer.objects.create(
            code="SCHEDULED",
            name="Scheduled Vendor",
            next_order_date=date(2026, 12, 1),
            order_interval_amount=2,
            order_interval_unit="weeks",
        )

        response = self.client.get(reverse("leadtime_index"))
        self.assertContains(response, "Next Order Dates")
        self.assertContains(response, "Scheduled Vendor")

        response = self.client.post(
            reverse("update_next_order_date", args=[manufacturer.pk]),
            {"next_order_date": "2026-12-15"},
        )

        self.assertRedirects(response, reverse("leadtime_index"))
        manufacturer.refresh_from_db()
        self.assertEqual(manufacturer.next_order_date, date(2026, 12, 15))

    def test_non_management_user_cannot_update_next_order_date(self):
        manufacturer = Manufacturer.objects.create(
            code="SCHEDULED",
            name="Scheduled Vendor",
            next_order_date=date(2026, 12, 1),
            order_interval_amount=2,
            order_interval_unit="weeks",
        )

        response = self.client.post(
            reverse("update_next_order_date", args=[manufacturer.pk]),
            {"next_order_date": "2026-12-15"},
        )

        self.assertEqual(response.status_code, 403)
        manufacturer.refresh_from_db()
        self.assertEqual(manufacturer.next_order_date, date(2026, 12, 1))

    def test_management_can_update_lead_time_and_return_to_calculator(self):
        management_group = Group.objects.create(name="Management")
        self.user.groups.add(management_group)
        lead_time = LeadTime.objects.get(manufacturer=self.active)
        return_url = (
            f"{reverse('pos:lead_time_calculator')}?tab=calculator&date=2026-12-01"
        )

        response = self.client.post(
            reverse("update_lead_time", args=[lead_time.pk]),
            {"lead_time": "6-8", "next": return_url},
        )

        self.assertRedirects(response, return_url)
        lead_time.refresh_from_db()
        self.assertEqual(lead_time.lead_time, "6-8")

    def test_autosave_returns_the_stored_lead_time_or_the_reason(self):
        self.user.groups.add(Group.objects.create(name="Management"))
        lead_time = LeadTime.objects.get(manufacturer=self.active)
        url = reverse("update_lead_time", args=[lead_time.pk])
        headers = {"Accept": "application/json"}

        response = self.client.post(url, {"lead_time": " 6-8 "}, headers=headers)
        self.assertEqual(response.json()["values"], {"lead_time": "6-8"})

        response = self.client.post(url, {"lead_time": "soon"}, headers=headers)
        self.assertEqual(response.status_code, 400)
        self.assertIn("such as 6 or 6-8", response.json()["message"])
        lead_time.refresh_from_db()
        self.assertEqual(lead_time.lead_time, "6-8")

    def test_non_management_user_cannot_update_lead_time(self):
        lead_time = LeadTime.objects.get(manufacturer=self.active)

        response = self.client.post(
            reverse("update_lead_time", args=[lead_time.pk]),
            {"lead_time": "6-8"},
        )

        self.assertEqual(response.status_code, 403)
        lead_time.refresh_from_db()
        self.assertEqual(lead_time.lead_time, "4")

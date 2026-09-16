from django.contrib.auth import get_user_model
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

    def test_index_hides_inactive_vendor_lead_times(self):
        response = self.client.get(reverse("leadtime_index"))

        self.assertContains(response, "Active Vendor")
        self.assertNotContains(response, "Inactive Vendor")


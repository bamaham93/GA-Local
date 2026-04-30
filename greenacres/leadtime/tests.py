from django.test import TestCase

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


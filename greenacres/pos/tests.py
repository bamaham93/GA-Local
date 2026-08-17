import io

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import ZipDeliveryRate


class PosDashboardTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="pos-staff", password="pw", is_staff=True
        )
        self.client.force_login(self.user)

    def test_dashboard_ok(self):
        response = self.client.get(reverse("pos:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Shed Calculator")
        self.assertContains(response, "Delivery Calculator")
        self.assertContains(response, "Calculator")

    def test_dashboard_vendor_links_button_uses_reference_page(self):
        response = self.client.get(reverse("pos:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Vendor Links")
        self.assertContains(response, 'href="/reference/vendor-links/"')

    def test_calculator_ok(self):
        response = self.client.get(reverse("pos:calculator"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "TI-84")
        self.assertContains(response, "calc-screen")
        self.assertContains(response, "calc-expr")

    def test_delivery_calculator_ok(self):
        response = self.client.get(reverse("pos:delivery_calculator"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "ZIP Code Lookup")
        self.assertContains(response, "zip-input")
        self.assertContains(response, "Fixed-Cost Items &amp; Delivery Add-Ons", html=True)
        self.assertContains(response, "See EBMS")
        self.assertContains(response, "Standard Site Prep - Gravel")
        self.assertContains(response, 'aria-label="More information about Standard Site Prep - Gravel"')
        self.assertContains(response, 'aria-label="Why See EBMS appears for Standard Site Prep - Gravel"')
        self.assertContains(response, "Check EBMS for current pricing and complete the sale there.")
        self.assertContains(response, "bootstrap_tooltips.js")
        self.assertNotContains(response, "Quote Required")


class ZipLookupViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="zip-user", password="pw")
        self.client.force_login(self.user)
        ZipDeliveryRate.objects.create(
            zip_code="30008",
            furniture_no_setup="97.00",
            furniture_with_setup="97.00",
            wide_6_8="97.00",
            wide_10_12="97.00",
            wide_14=None,
            bos="97.00",
            gazebo="97.00",
            pavilion="97.00",
            double_delivery="194.00",
            playset_with_setup="97.00",
            mule_delivery=None,
        )

    def test_lookup_found(self):
        response = self.client.get(reverse("pos:zip_lookup"), {"zip": "30008"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "30008")
        self.assertContains(response, "97")
        self.assertContains(response, "Build On Site")
        self.assertContains(response, "Mule Delivery")
        self.assertContains(response, "Not Available")
        self.assertContains(response, "How to use this:")
        self.assertContains(response, 'aria-label="More information about Mule Delivery"')
        self.assertContains(response, 'aria-label="Why Not Available appears for Mule Delivery"')
        self.assertContains(
            response,
            "No standard delivery rate is available for this ZIP/item in the calculator.",
        )

    def test_lookup_not_found(self):
        response = self.client.get(reverse("pos:zip_lookup"), {"zip": "99999"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No delivery rates found")

    def test_lookup_empty_zip(self):
        response = self.client.get(reverse("pos:zip_lookup"), {"zip": ""})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"")


class ZipDeliveryRateAdminCsvImportTests(TestCase):
    def setUp(self):
        self.admin_user = User.objects.create_superuser(
            username="admin", password="password", email="admin@example.com"
        )
        self.client.force_login(self.admin_user)

    def _make_csv(self, rows, header=None):
        header = header or (
            "ZIP,Furniture - No Setup,Furniture - w/ Setup,6-8 Wide Delivery,"
            "10-12 Wide Delivery,14 Wide Delivery,BOS,Gazebo Delivery,"
            "Pavilion Delivery,Double Delivery,Playset Delivery with Setup,Mule Delivery"
        )
        lines = [header] + [",".join(r) for r in rows]
        return io.BytesIO("\n".join(lines).encode())

    def test_csv_import_creates_records(self):
        csv_file = self._make_csv([
            ["30008", "$97.00", "$97.00", "$97.00", "$97.00", "N/A", "$97.00", "$97.00", "$97.00", "$194.00", "$97.00", "N/A"],
            ["30065", "$97.00", "$97.00", "$97.00", "$97.00", "N/A", "$97.00", "$97.00", "$97.00", "$194.00", "$97.00", "N/A"],
        ])
        csv_file.name = "rates.csv"
        url = reverse("admin:pos_zipdeliveryrate_import_csv")
        response = self.client.post(url, {"csv_file": csv_file}, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "2 created")
        self.assertEqual(ZipDeliveryRate.objects.count(), 2)

    def test_csv_import_updates_existing(self):
        ZipDeliveryRate.objects.create(zip_code="30008", furniture_no_setup="50.00")
        csv_file = self._make_csv([
            ["30008", "$97.00", "$97.00", "$97.00", "$97.00", "N/A", "$97.00", "$97.00", "$97.00", "$194.00", "$97.00", "N/A"],
        ])
        csv_file.name = "rates.csv"
        url = reverse("admin:pos_zipdeliveryrate_import_csv")
        response = self.client.post(url, {"csv_file": csv_file}, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "1 updated")
        rate = ZipDeliveryRate.objects.get(zip_code="30008")
        self.assertEqual(str(rate.furniture_no_setup), "97.00")

    def test_csv_import_no_file(self):
        url = reverse("admin:pos_zipdeliveryrate_import_csv")
        response = self.client.post(url, {}, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No file was uploaded")

    def test_csv_import_accepts_legacy_pavillion_header(self):
        csv_file = self._make_csv(
            [
                [
                    "30008",
                    "$97.00",
                    "$97.00",
                    "$97.00",
                    "$97.00",
                    "N/A",
                    "$97.00",
                    "$97.00",
                    "$97.00",
                    "$194.00",
                    "$97.00",
                    "N/A",
                ],
            ],
            header=(
                "ZIP,Furniture - No Setup,Furniture - w/ Setup,6-8 Wide Delivery,"
                "10-12 Wide Delivery,14 Wide Delivery,BOS,Gazebo Delivery,"
                "Pavillion Delivery,Double Delivery,Playset Delivery with Setup,Mule Delivery"
            ),
        )
        csv_file.name = "rates.csv"
        url = reverse("admin:pos_zipdeliveryrate_import_csv")
        response = self.client.post(url, {"csv_file": csv_file}, follow=True)
        self.assertEqual(response.status_code, 200)
        rate = ZipDeliveryRate.objects.get(zip_code="30008")
        self.assertEqual(str(rate.pavilion), "97.00")

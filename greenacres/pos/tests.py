import io
from datetime import date
from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.test import TestCase
from django.urls import reverse

from leadtime.models import LeadTime, Manufacturer

from .lead_time_calculator import (
    add_timeline_positions,
    build_calendar_months,
    calculate_lead_time_row,
    next_scheduled_order_date,
)
from .models import (
    DeliveryPriceGroup,
    DeliveryGroupSitePrepSurcharge,
    SitePrepType,
    ZipDeliveryRate,
    ZipSitePrepSurcharge,
)
from .site_prep_pricing import calculate_site_prep_price


DELIVERY_PRICES = {
    "furniture_no_setup": "97.00",
    "furniture_with_setup": "97.00",
    "wide_6_8": "97.00",
    "wide_10_12": "97.00",
    "wide_14": None,
    "bos": "97.00",
    "gazebo": "97.00",
    "pavilion": "97.00",
    "double_delivery": "194.00",
    "playset_with_setup": "97.00",
    "mule_delivery": None,
}


class PosDashboardTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="pos-staff", password="pw", is_staff=True
        )
        self.client.force_login(self.user)

    def test_dashboard_ok(self):
        response = self.client.get(reverse("pos:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Delivery &amp; Shed Calculator", html=True)
        self.assertContains(response, "Delivery Price Groups")
        self.assertContains(response, 'href="/admin/pos/deliverypricegroup/"')
        self.assertContains(response, "Calculator")
        self.assertContains(response, "Lead Time Calculator")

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
        self.assertContains(response, "Delivery &amp; Shed Calculator", html=True)
        self.assertContains(response, "zip-input")
        self.assertContains(response, "Delivery prices")
        self.assertContains(response, "Site-prep prices")
        self.assertContains(response, "Shed measurements")
        self.assertContains(response, "Fixed-cost items &amp; delivery add-ons", html=True)
        self.assertContains(response, "See EBMS")
        self.assertContains(response, "Standard Site Prep - Gravel")
        self.assertContains(response, 'aria-label="More information about Standard Site Prep - Gravel"')
        self.assertContains(response, 'aria-label="Why See EBMS appears for Standard Site Prep - Gravel"')
        self.assertContains(response, "Check EBMS for current pricing and complete the sale there.")

    def test_delivery_calculator_combines_zip_size_delivery_and_site_prep(self):
        group = DeliveryPriceGroup.objects.create(name="Calculator Group", **DELIVERY_PRICES)
        rate = ZipDeliveryRate.objects.create(
            zip_code="30008", delivery_price_group=group
        )
        prep_type = SitePrepType.objects.create(
            code="CALC-PREP",
            name="Calculator Gravel Prep",
            base_price="452.00",
            price_per_square_foot="2.75",
        )
        ZipSitePrepSurcharge.objects.create(
            zip_delivery_rate=rate,
            site_prep_type=prep_type,
            surcharge="75.00",
        )

        response = self.client.get(
            reverse("pos:delivery_calculator"),
            {"zip": "30008", "width": "8", "length": "16"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "ZIP 30008")
        self.assertContains(response, "$97.00")
        self.assertContains(response, "Calculator Gravel Prep")
        self.assertContains(response, "$75.00")
        self.assertContains(response, "$880.00")
        self.assertContains(response, "16 ft")
        self.assertContains(response, "48 ft")
        self.assertContains(response, "128 sq ft")

    def test_designer_estimate_shows_only_the_rates_for_this_shed(self):
        group = DeliveryPriceGroup.objects.create(
            name="Designer Group", wide_6_8="101.00", wide_10_12="202.00", bos="303.00"
        )
        ZipDeliveryRate.objects.create(
            zip_code="30008", delivery_price_group=group, site_prep_price_group=group
        )
        prep = SitePrepType.objects.create(
            name="Designer Gravel", base_price="100.00", price_per_square_foot="1.00"
        )
        url = reverse("pos:designer_delivery_estimate")
        size = {"zip": "30008", "width": "10", "length": "16"}

        response = self.client.get(url, size)
        self.assertContains(response, "$202.00")
        self.assertContains(response, prep.name)
        self.assertContains(response, "$260.00")
        self.assertNotContains(response, "$101.00")
        self.assertNotContains(response, "$303.00")

        response = self.client.get(url, {**size, "build_on_site": "1"})
        self.assertContains(response, "$303.00")
        self.assertContains(
            self.client.get(url, {**size, "width": "24"}), "No standard rate"
        )
        self.assertContains(
            self.client.get(url, {**size, "zip": "00000"}), "No delivery rates found"
        )
        self.client.logout()
        self.assertEqual(self.client.get(url, size).status_code, 302)

    def test_delivery_calculator_updates_delivery_prices_with_only_a_zip(self):
        group = DeliveryPriceGroup.objects.create(
            name="Furniture Delivery Group", **DELIVERY_PRICES
        )
        ZipDeliveryRate.objects.create(
            zip_code="30008", delivery_price_group=group
        )

        response = self.client.get(
            reverse("pos:delivery_calculator_results"), {"zip": "30008"}
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response, "pos/partials/delivery_calculator_results.html"
        )
        self.assertContains(response, "Delivery prices — ZIP 30008")
        self.assertContains(response, "$97.00")
        self.assertContains(
            response, "Enter a ZIP code and shed size to calculate site-prep prices."
        )

    def test_delivery_calculator_form_requests_live_results(self):
        response = self.client.get(reverse("pos:delivery_calculator"))

        self.assertContains(
            response,
            f'hx-get="{reverse("pos:delivery_calculator_results")}"',
        )
        self.assertContains(response, 'hx-target="#calculator-results"')
        self.assertContains(response, "Results update automatically.")

    def test_site_prep_uses_zone_surcharge_unless_zip_override_is_active(self):
        group = DeliveryPriceGroup.objects.create(
            name="Site Prep Zone", **DELIVERY_PRICES
        )
        rate = ZipDeliveryRate.objects.create(
            zip_code="30008", delivery_price_group=group
        )
        prep_type = SitePrepType.objects.create(
            code="ZONE-PREP",
            name="Zone Gravel Prep",
            base_price="400.00",
            price_per_square_foot="0.00",
        )
        DeliveryGroupSitePrepSurcharge.objects.create(
            delivery_price_group=group,
            site_prep_type=prep_type,
            surcharge="35.00",
        )

        response = self.client.get(
            reverse("pos:delivery_calculator_results"),
            {"zip": "30008", "width": "8", "length": "16"},
        )
        self.assertContains(response, "$35.00")
        self.assertContains(response, "ZIP zone")
        self.assertContains(response, "$440.00")

        surcharge = ZipSitePrepSurcharge.objects.create(
            zip_delivery_rate=rate,
            site_prep_type=prep_type,
            surcharge="80.00",
        )
        response = self.client.get(
            reverse("pos:delivery_calculator_results"),
            {"zip": "30008", "width": "8", "length": "16"},
        )
        self.assertContains(response, "$80.00")
        self.assertContains(response, "ZIP override")
        self.assertContains(response, "$480.00")

        surcharge.is_override = False
        surcharge.save(update_fields=["is_override"])
        response = self.client.get(
            reverse("pos:delivery_calculator_results"),
            {"zip": "30008", "width": "8", "length": "16"},
        )
        self.assertContains(response, "$35.00")
        self.assertContains(response, "ZIP zone")


class SitePrepPricingManagementTests(TestCase):
    def setUp(self):
        self.management_group = Group.objects.create(name="Management")
        self.user = User.objects.create_user(username="manager", password="pw")
        self.user.groups.add(self.management_group)
        self.client.force_login(self.user)
        self.group = DeliveryPriceGroup.objects.create(
            name="Zone 1", **DELIVERY_PRICES
        )
        self.rate = ZipDeliveryRate.objects.create(
            zip_code="30008", delivery_price_group=self.group
        )
        self.prep_type = SitePrepType.objects.create(
            code="MANAGEMENT-PREP",
            name="Management Gravel Prep",
            base_price="400.00",
            price_per_square_foot="1.00",
        )

    def test_management_page_is_available_to_management_and_explains_override(self):
        response = self.client.get(reverse("management:site_prep_pricing"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Site Prep ZIP Pricing")
        self.assertContains(response, "supersedes that zone's amount")
        self.assertContains(response, "ZIP override")
        self.assertContains(response, 'name="zip_mode_')

    def test_management_page_denies_regular_users_and_allows_admin_group(self):
        regular_user = User.objects.create_user(username="regular", password="pw")
        self.client.force_login(regular_user)
        response = self.client.get(reverse("management:site_prep_pricing"))
        self.assertEqual(response.status_code, 403)

        admin_group = Group.objects.create(name="Admin")
        admin_user = User.objects.create_user(username="pricing-admin", password="pw")
        admin_user.groups.add(admin_group)
        self.client.force_login(admin_user)
        response = self.client.get(reverse("management:site_prep_pricing"))
        self.assertEqual(response.status_code, 200)

    def test_save_updates_zone_price_assignment_and_direct_override(self):
        second_group = DeliveryPriceGroup.objects.create(
            name="Zone 2", **DELIVERY_PRICES
        )
        response = self.client.post(
            reverse("management:site_prep_pricing"),
            {
                "site_prep_type": str(self.prep_type.pk),
                "zone_filter": str(self.group.pk),
                f"group_surcharge_{self.group.pk}": "45.00",
                f"group_surcharge_{second_group.pk}": "25.00",
                f"zip_mode_{self.rate.pk}": "zip",
                f"zip_zone_{self.rate.pk}": str(second_group.pk),
                f"zip_surcharge_{self.rate.pk}": "90.00",
            },
        )

        self.assertRedirects(
            response,
            f"{reverse('management:site_prep_pricing')}?site_prep_type={self.prep_type.pk}&zone={self.group.pk}",
        )
        self.rate.refresh_from_db()
        self.assertEqual(self.rate.site_prep_price_group, second_group)
        self.assertEqual(
            DeliveryGroupSitePrepSurcharge.objects.get(
                delivery_price_group=self.group,
                site_prep_type=self.prep_type,
            ).surcharge,
            Decimal("45.00"),
        )
        override = ZipSitePrepSurcharge.objects.get(
            zip_delivery_rate=self.rate,
            site_prep_type=self.prep_type,
        )
        self.assertEqual(override.surcharge, Decimal("90.00"))
        self.assertTrue(override.is_override)


class LeadTimeCalculatorTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="lead-calc-user", password="pw")
        self.client.force_login(self.user)
        self.scheduled_manufacturer = Manufacturer.objects.create(
            code="CALCSCHEDULED",
            name="Scheduled Vendor",
            shipping_days=2,
            next_order_date=date(2026, 1, 1),
            order_interval_amount=2,
            order_interval_unit="weeks",
        )
        self.active_manufacturer = Manufacturer.objects.create(
            code="CALCACTIVE", name="Same-Day Vendor"
        )
        self.inactive_manufacturer = Manufacturer.objects.create(
            code="CALCINACTIVE", name="Inactive Calculator Vendor", active=False
        )
        self.scheduled_lead_time = LeadTime.objects.create(
            manufacturer=self.scheduled_manufacturer,
            product_line="Patio Sets",
            leadtime_units="wks",
            lead_time="6-7",
        )
        LeadTime.objects.create(
            manufacturer=self.active_manufacturer,
            product_line="Accessories",
            leadtime_units="days",
            lead_time="10",
        )
        LeadTime.objects.create(
            manufacturer=self.inactive_manufacturer,
            product_line="Hidden Line",
            leadtime_units="wks",
            lead_time="4",
        )

    def test_calculates_recurring_order_and_arrival_window(self):
        starting_date = date(2026, 1, 20)

        row = calculate_lead_time_row(self.scheduled_lead_time, starting_date)

        self.assertTrue(row["valid"])
        self.assertEqual(row["order_date"], date(2026, 1, 29))
        self.assertEqual(row["earliest_arrival"], date(2026, 3, 14))
        self.assertEqual(row["latest_arrival"], date(2026, 3, 21))

        add_timeline_positions([row], starting_date)
        self.assertGreater(row["wait_width"], 0)
        self.assertGreater(row["build_width"], 0)

    def test_monthly_schedule_returns_to_anchor_day_after_short_month(self):
        monthly_manufacturer = Manufacturer.objects.create(
            code="CALCMONTHLY",
            name="Month End Vendor",
            next_order_date=date(2026, 1, 31),
            order_interval_amount=1,
            order_interval_unit="months",
        )

        self.assertEqual(
            next_scheduled_order_date(monthly_manufacturer, date(2026, 3, 1)),
            date(2026, 3, 31),
        )

    def test_invalid_lead_time_is_not_calculated(self):
        invalid_lead_time = LeadTime.objects.create(
            manufacturer=self.active_manufacturer,
            product_line="Needs Setup",
            leadtime_units="wks",
            lead_time="about six",
        )

        row = calculate_lead_time_row(invalid_lead_time, date(2026, 1, 20))

        self.assertFalse(row["valid"])
        self.assertIn("Lead time must be", row["error"])

    def test_unscheduled_manufacturer_orders_on_starting_date(self):
        lead_time = LeadTime.objects.get(manufacturer=self.active_manufacturer)

        row = calculate_lead_time_row(lead_time, date(2026, 1, 20))

        self.assertTrue(row["valid"])
        self.assertEqual(row["order_date"], date(2026, 1, 20))
        self.assertEqual(row["earliest_arrival"], date(2026, 1, 30))

    def test_calendar_builds_multi_day_arrival_event_bar(self):
        lead_time = LeadTime.objects.get(manufacturer=self.active_manufacturer)
        lead_time.lead_time = "2-4"
        lead_time.save(update_fields=["lead_time"])
        starting_date = date(2026, 1, 5)
        row = calculate_lead_time_row(lead_time, starting_date)

        months = build_calendar_months([row], starting_date)
        arrival_events = [
            event
            for month in months
            for week in month["weeks"]
            for event in week["events"]
            if event["event_type"] == "arrival"
        ]

        self.assertTrue(arrival_events)
        self.assertTrue(
            any(event["grid_end"] > event["grid_start"] + 1 for event in arrival_events)
        )
        self.assertEqual(arrival_events[0]["label"], "Same-Day Vendor — Accessories")

    def test_calculator_page_shows_active_rows_dates_and_graphics(self):
        response = self.client.get(
            reverse("pos:lead_time_calculator"), {"date": "2026-01-20"}
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Scheduled Vendor")
        self.assertContains(response, "Patio Sets")
        self.assertContains(response, "Jan 29, 2026")
        self.assertContains(response, "Mar 14, 2026")
        self.assertContains(response, "Arrival Calendar")
        self.assertContains(response, "arrival-timeline")
        self.assertContains(response, "timeline-build")
        self.assertContains(response, "timeline-window")
        self.assertNotContains(response, "timeline-legend")
        self.assertContains(response, "calendar-event-lanes")
        self.assertNotContains(response, "Inactive Calculator Vendor")

    def test_invalid_date_returns_to_today_with_clear_message(self):
        response = self.client.get(
            reverse("pos:lead_time_calculator"), {"date": "not-a-date"}
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Enter a valid calculation date")

    def test_partial_manufacturer_schedule_is_rejected(self):
        manufacturer = Manufacturer(
            code="CALCPARTIAL",
            name="Partial Schedule Vendor",
            next_order_date=date(2026, 2, 1),
        )

        with self.assertRaises(ValidationError):
            manufacturer.full_clean()


    def test_calculator_groups_rows_into_category_accordions(self):
        shed_manufacturer = Manufacturer.objects.create(
            code="CALCSHED",
            name="Calculator Shed Vendor",
            category="sheds",
        )
        LeadTime.objects.create(
            manufacturer=shed_manufacturer,
            product_line="Sheds",
            leadtime_units="wks",
            lead_time="8",
        )

        response = self.client.get(reverse("pos:lead_time_calculator"))

        self.assertContains(response, 'id="collapse-furniture"')
        self.assertContains(response, 'id="collapse-sheds"')
        self.assertContains(response, "Best:")
        self.assertContains(response, "Worst:")
        self.assertContains(response, "Calculator Shed Vendor")

    def test_next_order_editor_is_management_only(self):
        management_group = Group.objects.create(name="Management")
        self.user.groups.add(management_group)

        response = self.client.get(reverse("pos:lead_time_calculator"))

        self.assertContains(response, "Next Order Dates")
        self.assertContains(response, "Scheduled Vendor")
        self.assertContains(response, "Update Lead Times")
        self.assertContains(
            response,
            reverse("update_lead_time", args=[self.scheduled_lead_time.pk]),
        )



class ZipLookupViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="zip-user", password="pw")
        self.client.force_login(self.user)
        self.group = DeliveryPriceGroup.objects.create(
            name="Group 1", **DELIVERY_PRICES
        )
        ZipDeliveryRate.objects.create(
            zip_code="30008",
            delivery_price_group=self.group,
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

    def test_group_price_change_applies_to_every_assigned_zip(self):
        ZipDeliveryRate.objects.create(
            zip_code="30065", delivery_price_group=self.group
        )
        self.group.furniture_no_setup = "125.00"
        self.group.save(update_fields=["furniture_no_setup"])

        response = self.client.get(reverse("pos:zip_lookup"), {"zip": "30065"})

        self.assertContains(response, "$125.00")

    def test_zip_cannot_be_assigned_twice(self):
        with self.assertRaises(IntegrityError):
            ZipDeliveryRate.objects.create(
                zip_code="30008", delivery_price_group=self.group
            )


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
        self.assertEqual(DeliveryPriceGroup.objects.count(), 1)

    def test_csv_import_updates_existing(self):
        old_group = DeliveryPriceGroup.objects.create(name="Old group")
        ZipDeliveryRate.objects.create(
            zip_code="30008", delivery_price_group=old_group
        )
        csv_file = self._make_csv([
            ["30008", "$97.00", "$97.00", "$97.00", "$97.00", "N/A", "$97.00", "$97.00", "$97.00", "$194.00", "$97.00", "N/A"],
        ])
        csv_file.name = "rates.csv"
        url = reverse("admin:pos_zipdeliveryrate_import_csv")
        response = self.client.post(url, {"csv_file": csv_file}, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "1 updated")
        rate = ZipDeliveryRate.objects.get(zip_code="30008")
        self.assertEqual(str(rate.delivery_price_group.furniture_no_setup), "97.00")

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
        self.assertEqual(str(rate.delivery_price_group.pavilion), "97.00")

    def test_group_table_displays_each_zip_once(self):
        group = DeliveryPriceGroup.objects.create(name="Group 1", **DELIVERY_PRICES)
        ZipDeliveryRate.objects.create(zip_code="30008", delivery_price_group=group)
        ZipDeliveryRate.objects.create(zip_code="30065", delivery_price_group=group)

        response = self.client.get(reverse("admin:pos_deliverypricegroup_changelist"))

        self.assertContains(response, "Group 1")
        self.assertContains(response, "30008, 30065")


class SitePrepPricingTests(TestCase):
    def setUp(self):
        self.admin_user = User.objects.create_superuser(
            username="site-prep-admin", password="password", email="admin@example.com"
        )
        self.client.force_login(self.admin_user)
        self.prep_type = SitePrepType.objects.create(
            code="TEST-PREP",
            name="Test Gravel Prep",
            base_price="452.00",
            price_per_square_foot="2.75",
            material_depth_inches="6.00",
            material_price_per_ton="30.00",
        )
        group = DeliveryPriceGroup.objects.create(
            name="Site prep group", **DELIVERY_PRICES
        )
        self.rate = ZipDeliveryRate.objects.create(
            zip_code="30008", delivery_price_group=group
        )
        ZipSitePrepSurcharge.objects.create(
            zip_delivery_rate=self.rate,
            site_prep_type=self.prep_type,
            surcharge="75.00",
        )

    def test_admin_pricing_preview_opens_without_a_selected_type(self):
        response = self.client.get(reverse("admin:pos_sitepreptype_pricing_preview"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Site Prep Pricing Review")
        self.assertContains(response, "Choose a type")

    def test_admin_pricing_preview_requires_site_prep_view_permission(self):
        user_without_permission = User.objects.create_user(
            username="site-prep-staff", password="password", is_staff=True
        )
        self.client.force_login(user_without_permission)

        response = self.client.get(
            reverse("admin:pos_sitepreptype_pricing_preview")
        )

        self.assertEqual(response.status_code, 403)

    def test_calculation_adds_surcharge_before_rounding_and_includes_materials(self):
        result = calculate_site_prep_price(self.prep_type, 8, 16, "75.00")

        self.assertEqual(str(result["area"]), "128")
        self.assertEqual(str(result["local_price"]), "804.00")
        self.assertEqual(str(result["price_before_rounding"]), "879.00")
        self.assertEqual(str(result["final_price"]), "880.00")
        self.assertEqual(str(result["cubic_yards"]), "2.37")
        self.assertEqual(str(result["minimum_tons"]), "3.32")
        self.assertEqual(str(result["maximum_tons"]), "3.56")
        self.assertEqual(str(result["minimum_material_cost"]), "99.56")
        self.assertEqual(str(result["maximum_material_cost"]), "106.67")

    def test_admin_pricing_preview_shows_all_price_inputs_for_selected_size(self):
        response = self.client.get(
            reverse("admin:pos_sitepreptype_pricing_preview"),
            {
                "site_prep_type": self.prep_type.pk,
                "zip_code": "30008",
                "width": "8",
                "length": "16",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "8 × 16 Site Prep")
        self.assertContains(response, "$452.00")
        self.assertContains(response, "$2.75/sq ft")
        self.assertContains(response, "$75.00")
        self.assertContains(response, "$880.00")
        self.assertContains(response, "2.37")
        self.assertContains(response, "$30.00/ton")
        self.assertContains(response, "3.32")
        self.assertContains(response, "3.56")
        self.assertContains(response, "$99.56")
        self.assertContains(response, "$106.67")

    def test_admin_pricing_preview_can_show_all_standard_sizes(self):
        response = self.client.get(
            reverse("admin:pos_sitepreptype_pricing_preview"),
            {"site_prep_type": self.prep_type.pk, "zip_code": "30008", "view": "table"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "All Standard Sizes: Test Gravel Prep")
        self.assertContains(response, "24 × 36")



class SitePrepViewerTests(TestCase):
    def test_viewer_requires_login_and_is_linked_from_pos(self):
        url = reverse("pos:site_prep")
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(User.objects.create_user(username="prep-demo"))
        for name in ("dashboard", "delivery_calculator"):
            self.assertContains(self.client.get(reverse("pos:" + name)), url)
        response = self.client.get(url)
        designer = reverse("shed-designer")
        self.assertRedirects(response, f"{designer}?view=site")
        self.assertContains(self.client.get(designer), "Retaining wall")

from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from stores.models import CategoryRevenue, MonthlyRevenue, Store


def _make_group(name):
    group, _created = Group.objects.get_or_create(name=name)
    return group


class RevenueDashboardTest(TestCase):
    def setUp(self):
        self.management_group = _make_group("Management")
        self.store_a = Store.objects.create(
            name="Revenue Test Cartersville",
            code="revenue-test-cartersville",
        )
        self.store_b = Store.objects.create(
            name="Revenue Test Marietta",
            code="revenue-test-marietta",
        )
        self.store_a_group = _make_group("Store: Revenue Test Cartersville")
        self.store_b_group = _make_group("Store: Revenue Test Marietta")

        self.manager = User.objects.create_user(username="manager", password="pw")
        self.manager.groups.add(self.management_group, self.store_a_group)

        self.other_manager = User.objects.create_user(username="manager2", password="pw")
        self.other_manager.groups.add(self.management_group, self.store_b_group)

        self.regular_user = User.objects.create_user(username="staff", password="pw")
        self.regular_user.groups.add(self.store_a_group)

    def test_revenue_dashboard_requires_management_group(self):
        self.client.force_login(self.regular_user)
        response = self.client.get(reverse("management:revenue_dashboard"))
        self.assertEqual(response.status_code, 403)

    def test_revenue_dashboard_creates_current_year_for_authorized_stores(self):
        self.client.force_login(self.manager)
        response = self.client.get(reverse("management:revenue_dashboard"))

        self.assertEqual(response.status_code, 200)
        current_year = timezone.localdate().year
        self.assertTrue(
            MonthlyRevenue.objects.filter(
                store=self.store_a,
                year=current_year,
            ).exists()
        )
        self.assertFalse(
            MonthlyRevenue.objects.filter(
                store=self.store_b,
                year=current_year,
            ).exists()
        )

    def test_manager_can_save_monthly_revenue_for_authorized_store(self):
        self.client.force_login(self.manager)
        current_year = timezone.localdate().year

        response = self.client.post(
            reverse("management:revenue_dashboard"),
            {
                "store": self.store_a.pk,
                "year": current_year,
                "jan": "139830",
                "feb": "127056.50",
                "mar": "",
                "apr": "",
                "may": "",
                "jun": "",
                "jul": "",
                "aug": "",
                "sep": "",
                "oct": "",
                "nov": "",
                "dec": "",
            },
        )

        self.assertEqual(response.status_code, 200)
        record = MonthlyRevenue.objects.get(store=self.store_a, year=current_year)
        self.assertEqual(record.jan, Decimal("139830.00"))
        self.assertEqual(record.feb, Decimal("127056.50"))
        self.assertIsNone(record.mar)

    def test_manager_can_add_historical_year_for_authorized_store(self):
        self.client.force_login(self.manager)
        current_year = timezone.localdate().year

        response = self.client.post(
            reverse("management:revenue_dashboard"),
            {
                "action": "add_year",
                "store": self.store_a.pk,
                "year": current_year,
                "new_year": "2024",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            MonthlyRevenue.objects.filter(store=self.store_a, year=2024).exists()
        )
        self.assertEqual(response.context["selected_year"], 2024)

    def test_manager_cannot_save_revenue_for_unauthorized_store(self):
        self.client.force_login(self.manager)
        current_year = timezone.localdate().year

        response = self.client.post(
            reverse("management:revenue_dashboard"),
            {
                "store": self.store_b.pk,
                "year": current_year,
                "jan": "999999",
                "feb": "",
                "mar": "",
                "apr": "",
                "may": "",
                "jun": "",
                "jul": "",
                "aug": "",
                "sep": "",
                "oct": "",
                "nov": "",
                "dec": "",
            },
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(
            MonthlyRevenue.objects.filter(
                store=self.store_b,
                year=current_year,
                jan=Decimal("999999.00"),
            ).exists()
        )

    def test_monthly_and_annual_comparison_context(self):
        MonthlyRevenue.objects.create(
            store=self.store_a,
            year=2025,
            jan=Decimal("100.00"),
            feb=Decimal("200.00"),
        )
        MonthlyRevenue.objects.create(
            store=self.store_a,
            year=2026,
            jan=Decimal("150.00"),
            feb=Decimal("250.00"),
        )
        self.client.force_login(self.manager)

        response = self.client.get(
            reverse("management:revenue_dashboard"),
            {"store": self.store_a.pk, "year": 2026},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["annual_total"], Decimal("400.00"))
        self.assertEqual(response.context["previous_annual_total"], Decimal("300.00"))
        self.assertEqual(response.context["annual_variance"], Decimal("100.00"))
        self.assertEqual(response.context["annual_rows"][0]["year"], timezone.localdate().year)

    def test_manager_can_import_category_sales_summary_csv(self):
        self.client.force_login(self.manager)
        csv_text = (
            '" 5/1/2026 to 5/31/2026","%Sale","5/1/2025 to 5/31/2025","%Sale",'
            '"Patio Furniture Sales - Marietta : 37.5%","$7,669",4.0%,"$5,576",1.9%\n'
            '" 5/1/2026 to 5/31/2026","%Sale","5/1/2025 to 5/31/2025","%Sale",'
            '"Customer Discounts - Marietta : 0.0%","$-14,133",7.3%,"$-6,762",2.2%\n'
        )

        response = self.client.post(
            reverse("management:revenue_dashboard"),
            {
                "action": "import_csv",
                "store": self.store_a.pk,
                "year": timezone.localdate().year,
                "csv_file": SimpleUploadedFile(
                    "sales.csv",
                    csv_text.encode("utf-8"),
                    content_type="text/csv",
                ),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            CategoryRevenue.objects.get(
                store=self.store_a,
                year=2026,
                month=5,
                category="Patio Furniture Sales",
            ).amount,
            Decimal("7669.00"),
        )
        record_2026 = MonthlyRevenue.objects.get(store=self.store_a, year=2026)
        record_2025 = MonthlyRevenue.objects.get(store=self.store_a, year=2025)
        self.assertEqual(record_2026.may, Decimal("-6464.00"))
        self.assertEqual(record_2025.may, Decimal("-1186.00"))

    def test_category_filter_limits_dashboard_totals(self):
        CategoryRevenue.objects.create(
            store=self.store_a,
            year=2026,
            month=5,
            category="Patio Furniture Sales",
            amount=Decimal("100.00"),
        )
        CategoryRevenue.objects.create(
            store=self.store_a,
            year=2025,
            month=5,
            category="Patio Furniture Sales",
            amount=Decimal("80.00"),
        )
        CategoryRevenue.objects.create(
            store=self.store_a,
            year=2026,
            month=5,
            category="Poly Furniture Sales",
            amount=Decimal("300.00"),
        )
        CategoryRevenue.objects.create(
            store=self.store_a,
            year=2025,
            month=5,
            category="Poly Furniture Sales",
            amount=Decimal("200.00"),
        )
        self.client.force_login(self.manager)

        response = self.client.get(
            reverse("management:revenue_dashboard"),
            {
                "store": self.store_a.pk,
                "year": 2026,
                "start_month": "2026-05",
                "end_month": "2026-05",
                "categories": ["Patio Furniture Sales"],
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["selected_categories"], ["Patio Furniture Sales"])
        self.assertEqual(response.context["range_current_total"], Decimal("100.00"))
        self.assertEqual(response.context["range_previous_total"], Decimal("80.00"))

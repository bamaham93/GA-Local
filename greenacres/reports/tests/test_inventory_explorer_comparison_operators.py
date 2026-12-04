from datetime import date

from django.contrib.auth import get_user_model
from django.http import QueryDict
from django.test import TestCase
from django.urls import reverse
from inventory.models import Shed
from reports.querying.inventory_explorer import (ExplorerParams,
                                                 build_queryset, parse_params)


class InventoryExplorerComparisonOperatorTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.user = User.objects.create_user(
            username="comparison-operator-user",
            password="testpass123",
            is_staff=True,
        )

        Shed.objects.create(
            serial="INV-10X12",
            width="10",
            length="12",
            style="M",
            status=Shed.Status.INVENTORY,
        )
        Shed.objects.create(
            serial="INV-12X16",
            width="12",
            length="16",
            style="M",
            status=Shed.Status.INVENTORY,
        )
        Shed.objects.create(
            serial="INV-14X20",
            width="14",
            length="20",
            style="M",
            status=Shed.Status.INVENTORY,
        )

        Shed.objects.create(
            serial="SOLD-2023-06",
            width="10",
            length="12",
            style="M",
            status=Shed.Status.SOLD,
            pickup_date=date(2023, 6, 15),
        )
        Shed.objects.create(
            serial="SOLD-2024-02",
            width="10",
            length="12",
            style="M",
            status=Shed.Status.SOLD,
            pickup_date=date(2024, 2, 10),
        )
        Shed.objects.create(
            serial="SOLD-2025-01",
            width="10",
            length="12",
            style="M",
            status=Shed.Status.SOLD,
            pickup_date=date(2025, 1, 20),
        )

    def setUp(self):
        self.client.force_login(self.user)

    def test_parse_params_reads_comparison_operators(self):
        params = parse_params(
            QueryDict(
                "scope=inventory&width=12&width_op=gt&length=16&length_op=lt&year=2024&year_op=lt&month=6&month_op=gt"
            )
        )
        self.assertEqual(params.width, "12")
        self.assertEqual(params.width_op, "gt")
        self.assertEqual(params.length, "16")
        self.assertEqual(params.length_op, "lt")
        self.assertEqual(params.sold_year, 2024)
        self.assertEqual(params.sold_year_op, "lt")
        self.assertEqual(params.sold_month, 6)
        self.assertEqual(params.sold_month_op, "gt")

    def test_build_queryset_width_operator_filters(self):
        params = ExplorerParams(scope="inventory", width="12", width_op="gt")
        serials = set(build_queryset(params).values_list("serial", flat=True))
        self.assertEqual(serials, {"INV-14X20"})

        params = ExplorerParams(scope="inventory", width="12", width_op="lt")
        serials = set(build_queryset(params).values_list("serial", flat=True))
        self.assertEqual(serials, {"INV-10X12"})

        params = ExplorerParams(scope="inventory", width="12", width_op="eq")
        serials = set(build_queryset(params).values_list("serial", flat=True))
        self.assertEqual(serials, {"INV-12X16"})

    def test_build_queryset_length_operator_filters(self):
        params = ExplorerParams(scope="inventory", length="16", length_op="gt")
        serials = set(build_queryset(params).values_list("serial", flat=True))
        self.assertEqual(serials, {"INV-14X20"})

    def test_build_queryset_sold_year_and_month_operators(self):
        params = ExplorerParams(scope="sold", sold_year=2024, sold_year_op="gt")
        serials = set(build_queryset(params).values_list("serial", flat=True))
        self.assertEqual(serials, {"SOLD-2025-01"})

        params = ExplorerParams(scope="sold", sold_month=2, sold_month_op="lt")
        serials = set(build_queryset(params).values_list("serial", flat=True))
        self.assertEqual(serials, {"SOLD-2025-01"})

    def test_inventory_explorer_page_has_operator_controls(self):
        response = self.client.get(reverse("inventory_explorer"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode("utf-8")

        self.assertIn('name="width_op"', html)
        self.assertIn('name="length_op"', html)
        self.assertIn('name="year_op"', html)
        self.assertIn('name="month_op"', html)
        self.assertIn('value="gt"', html)
        self.assertIn('value="lt"', html)
        self.assertIn('value="eq"', html)

    def test_inventory_explorer_page_displays_active_operator_summary(self):
        response = self.client.get(reverse("inventory_explorer"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode("utf-8")

        self.assertIn('id="active-filter-summary"', html)
        self.assertIn("Comparison filters", html)
        self.assertIn("more than", html)
        self.assertIn("less than", html)
        self.assertIn("exactly", html)

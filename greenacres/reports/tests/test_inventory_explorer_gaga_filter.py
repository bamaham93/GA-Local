# reports/tests/test_inventory_explorer_gaga_filter.py
"""
Tests for filtering pipeline and both scopes to GAGA customer codes only.
"""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from inventory.models import Shed

from reports.querying.inventory_explorer import (
    GARAGE_STYLE_FILTER,
    GARAGE_STYLE_VALUES,
    ExplorerParams,
    build_queryset,
)


def _inventory_garage_serial(style):
    return f"INV-GARAGE-{style}".upper()


class InventoryExplorerGAGAFilterTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.user = User.objects.create_user(
            username="tester",
            password="testpass123",
            is_staff=True,
        )

        # Create test sheds with various customer codes and statuses
        # INVENTORY sheds (should appear in "inventory" and "both" scopes)
        Shed.objects.create(
            serial="INV-GAGA1",
            width="10",
            length="12",
            style="M",
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status=Shed.Status.INVENTORY,
            customer_code="GAGA",
        )
        Shed.objects.create(
            serial="INV-OTHER1",
            width="10",
            length="12",
            style="M",
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status=Shed.Status.INVENTORY,
            customer_code="SMITH",
        )
        Shed.objects.create(
            serial="INV-NONE",
            width="10",
            length="12",
            style="M",
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status=Shed.Status.INVENTORY,
            customer_code="",
        )
        for style in GARAGE_STYLE_VALUES:
            Shed.objects.create(
                serial=_inventory_garage_serial(style),
                width="12",
                length="20",
                style=style,
                siding_color="Whi",
                trim_color="Black",
                roofing_color="DBla",
                status=Shed.Status.INVENTORY,
            )

        # TO_ORDER sheds (should appear in "pipeline" and "both" scopes - only GAGA)
        Shed.objects.create(
            serial="TO-GAGA1",
            width="12",
            length="16",
            style="CC",
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status=Shed.Status.TO_ORDER,
            customer_code="GAGA",
        )
        Shed.objects.create(
            serial="TO-GAGA2",
            width="12",
            length="16",
            style="CC",
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status=Shed.Status.TO_ORDER,
            customer_code="gaga",  # lowercase - should still match
        )
        Shed.objects.create(
            serial="TO-GAGA3",
            width="12",
            length="16",
            style="CC",
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status=Shed.Status.TO_ORDER,
            customer_code=" GAGA ",  # with whitespace - should still match
        )
        Shed.objects.create(
            serial="TO-OTHER1",
            width="12",
            length="16",
            style="CC",
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status=Shed.Status.TO_ORDER,
            customer_code="JONES",
        )

        # ORDERED sheds (should appear in "pipeline" and "both" scopes - only GAGA)
        Shed.objects.create(
            serial="ORD-GAGA1",
            width="14",
            length="20",
            style="DBarn",
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status=Shed.Status.ORDERED,
            customer_code="GaGa",  # mixed case - should still match
        )
        Shed.objects.create(
            serial="ORD-OTHER1",
            width="14",
            length="20",
            style="DBarn",
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status=Shed.Status.ORDERED,
            customer_code="BROWN",
        )
        Shed.objects.create(
            serial="ORD-NONE",
            width="14",
            length="20",
            style="DBarn",
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status=Shed.Status.ORDERED,
            customer_code=None,
        )

        # SOLD sheds (should appear in "sold" scope only)
        Shed.objects.create(
            serial="SOLD-GAGA1",
            width="10",
            length="12",
            style="M",
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status=Shed.Status.SOLD,
            customer_code="GAGA",
        )
        Shed.objects.create(
            serial="SOLD-DW-GARAGE",
            width="24",
            length="24",
            style=Shed.Style.DOUBLE_WIDE_GARAGE,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status=Shed.Status.SOLD,
            customer_code="GARAGE",
        )

    def setUp(self):
        self.client.force_login(self.user)

    def test_inventory_scope_includes_all_inventory_sheds(self):
        """Inventory scope should show all INVENTORY sheds, regardless of customer code."""
        params = ExplorerParams(scope="inventory")
        qs = build_queryset(params)
        serials = list(qs.values_list("serial", flat=True))

        # Should include all INVENTORY sheds
        self.assertIn("INV-GAGA1", serials)
        self.assertIn("INV-OTHER1", serials)
        self.assertIn("INV-NONE", serials)
        for style in GARAGE_STYLE_VALUES:
            self.assertIn(_inventory_garage_serial(style), serials)

        # Should not include any other statuses
        self.assertNotIn("TO-GAGA1", serials)
        self.assertNotIn("TO-OTHER1", serials)
        self.assertNotIn("ORD-GAGA1", serials)
        self.assertNotIn("ORD-OTHER1", serials)
        self.assertNotIn("SOLD-GAGA1", serials)

        # Total should be 8 (3 regular inventory + 5 garage styles)
        self.assertEqual(qs.count(), 8)

    def test_pipeline_scope_includes_only_gaga_sheds(self):
        """Pipeline scope should show only TO_ORDER and ORDERED sheds with GAGA customer code."""
        params = ExplorerParams(scope="pipeline")
        qs = build_queryset(params)
        serials = list(qs.values_list("serial", flat=True))

        # Should include GAGA pipeline sheds (various case/whitespace)
        self.assertIn("TO-GAGA1", serials)
        self.assertIn("TO-GAGA2", serials)  # lowercase
        self.assertIn("TO-GAGA3", serials)  # with whitespace
        self.assertIn("ORD-GAGA1", serials)  # mixed case

        # Should NOT include non-GAGA pipeline sheds
        self.assertNotIn("TO-OTHER1", serials)
        self.assertNotIn("ORD-OTHER1", serials)
        self.assertNotIn("ORD-NONE", serials)

        # Should NOT include inventory or sold sheds
        self.assertNotIn("INV-GAGA1", serials)
        self.assertNotIn("SOLD-GAGA1", serials)

        # Total should be 4 (only GAGA pipeline sheds)
        self.assertEqual(qs.count(), 4)

    def test_both_scope_includes_inventory_and_gaga_pipeline_only(self):
        """Both scope should show all INVENTORY sheds and only GAGA pipeline sheds."""
        params = ExplorerParams(scope="both")
        qs = build_queryset(params)
        serials = list(qs.values_list("serial", flat=True))

        # Should include all INVENTORY sheds
        self.assertIn("INV-GAGA1", serials)
        self.assertIn("INV-OTHER1", serials)
        self.assertIn("INV-NONE", serials)
        for style in GARAGE_STYLE_VALUES:
            self.assertIn(_inventory_garage_serial(style), serials)

        # Should include GAGA pipeline sheds
        self.assertIn("TO-GAGA1", serials)
        self.assertIn("TO-GAGA2", serials)
        self.assertIn("TO-GAGA3", serials)
        self.assertIn("ORD-GAGA1", serials)

        # Should NOT include non-GAGA pipeline sheds
        self.assertNotIn("TO-OTHER1", serials)
        self.assertNotIn("ORD-OTHER1", serials)
        self.assertNotIn("ORD-NONE", serials)

        # Should NOT include sold sheds
        self.assertNotIn("SOLD-GAGA1", serials)

        # Total should be 12 (8 inventory + 4 GAGA pipeline)
        self.assertEqual(qs.count(), 12)

    def test_sold_scope_includes_all_sold_sheds(self):
        """Sold scope should show all SOLD sheds, regardless of customer code."""
        params = ExplorerParams(scope="sold")
        qs = build_queryset(params)
        serials = list(qs.values_list("serial", flat=True))

        # Should include sold sheds
        self.assertIn("SOLD-GAGA1", serials)
        self.assertIn("SOLD-DW-GARAGE", serials)

        # Should not include any other statuses
        self.assertNotIn("INV-GAGA1", serials)
        self.assertNotIn("TO-GAGA1", serials)
        self.assertNotIn("ORD-GAGA1", serials)

        # Total should be 2
        self.assertEqual(qs.count(), 2)

    def test_garage_style_filter_includes_all_inventory_garage_styles(self):
        params = ExplorerParams(scope="inventory", style=GARAGE_STYLE_FILTER)
        qs = build_queryset(params)
        serials = set(qs.values_list("serial", flat=True))

        self.assertEqual(
            serials,
            {_inventory_garage_serial(style) for style in GARAGE_STYLE_VALUES},
        )

    def test_garage_style_filter_applies_to_sold_scope(self):
        params = ExplorerParams(scope="sold", style=GARAGE_STYLE_FILTER)
        qs = build_queryset(params)
        serials = set(qs.values_list("serial", flat=True))

        self.assertEqual(serials, {"SOLD-DW-GARAGE"})

    def test_gaga_filter_case_insensitive(self):
        """GAGA filter should be case-insensitive."""
        params = ExplorerParams(scope="pipeline")
        qs = build_queryset(params)
        serials = list(qs.values_list("serial", flat=True))

        # All these variations should be included
        self.assertIn("TO-GAGA1", serials)  # GAGA
        self.assertIn("TO-GAGA2", serials)  # gaga
        self.assertIn("ORD-GAGA1", serials)  # GaGa

    def test_gaga_filter_trims_whitespace(self):
        """GAGA filter should trim whitespace."""
        params = ExplorerParams(scope="pipeline")
        qs = build_queryset(params)
        serials = list(qs.values_list("serial", flat=True))

        # Should include shed with whitespace around GAGA
        self.assertIn("TO-GAGA3", serials)  # " GAGA "

    def test_inventory_explorer_view_with_pipeline_scope(self):
        """Integration test: inventory_explorer_data JSON endpoint with pipeline scope."""
        url = reverse("inventory_explorer_data")
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        serials = [s["serial"] for s in data["sheds"]]

        # All pipeline sheds are returned; scope filtering happens client-side.
        # Verify GAGA pipeline sheds are present with correct is_gaga flag.
        gaga_pipeline = [
            s for s in data["sheds"]
            if s["serial"] in ("TO-GAGA1", "TO-GAGA2", "TO-GAGA3", "ORD-GAGA1")
        ]
        self.assertEqual(len(gaga_pipeline), 4)
        for shed in gaga_pipeline:
            self.assertTrue(shed["is_gaga"])
            self.assertIn(shed["status"], ("toord", "ordd"))

        # Non-GAGA pipeline sheds present but flagged correctly
        non_gaga = [s for s in data["sheds"] if s["serial"] in ("TO-OTHER1", "ORD-OTHER1")]
        for shed in non_gaga:
            self.assertFalse(shed["is_gaga"])

        # Sold sheds not in scope for pipeline — but they appear in the full JSON dataset;
        # the client handles scope filtering.
        self.assertIn("SOLD-GAGA1", serials)

    def test_inventory_explorer_view_with_both_scope(self):
        """Integration test: inventory_explorer_data returns data for all explorer scopes."""
        url = reverse("inventory_explorer_data")
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        serials = [s["serial"] for s in data["sheds"]]

        # All inventory, pipeline, and sold sheds present in the JSON
        for serial in (
            "INV-GAGA1", "INV-OTHER1", "INV-NONE",
            "TO-GAGA1", "TO-GAGA2", "TO-GAGA3", "ORD-GAGA1",
            "TO-OTHER1", "ORD-OTHER1", "SOLD-GAGA1", "SOLD-DW-GARAGE",
        ):
            self.assertIn(serial, serials)
        for style in GARAGE_STYLE_VALUES:
            self.assertIn(_inventory_garage_serial(style), serials)

        # Inventory sheds have status='inv'
        inv_sheds = {s["serial"]: s for s in data["sheds"] if s["serial"].startswith("INV-")}
        for shed in inv_sheds.values():
            self.assertEqual(shed["status"], "inv")

        # GAGA pipeline sheds are flagged correctly
        gaga_pipe = {s["serial"]: s for s in data["sheds"]
                     if s["serial"] in ("TO-GAGA1", "ORD-GAGA1")}
        for shed in gaga_pipe.values():
            self.assertTrue(shed["is_gaga"])

        # Non-GAGA pipeline sheds are flagged correctly
        non_gaga = {s["serial"]: s for s in data["sheds"]
                    if s["serial"] in ("TO-OTHER1", "ORD-OTHER1")}
        for shed in non_gaga.values():
            self.assertFalse(shed["is_gaga"])

    def test_inventory_explorer_view_with_inventory_scope(self):
        """Integration test: inventory_explorer_data includes inventory sheds."""
        url = reverse("inventory_explorer_data")
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        serials = [s["serial"] for s in data["sheds"]]

        # All inventory sheds are present
        self.assertIn("INV-GAGA1", serials)
        self.assertIn("INV-OTHER1", serials)
        self.assertIn("INV-NONE", serials)


class InventoryExplorerSoldScopeDateFilterTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.user = User.objects.create_user(
            username="sold_scope_tester",
            password="testpass123",
            is_staff=True,
        )
        Shed.objects.create(
            serial="SOLD-2024-02",
            width="10",
            length="12",
            style="M",
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status=Shed.Status.SOLD,
            pickup_date="2024-02-05",
            customer_code="ABC",
        )
        Shed.objects.create(
            serial="SOLD-2023-06",
            width="10",
            length="12",
            style="M",
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status=Shed.Status.SOLD,
            pickup_date="2023-06-12",
            customer_code="XYZ",
        )

    def setUp(self):
        self.client.force_login(self.user)

    def test_sold_scope_year_and_month_filters_apply(self):
        """JSON endpoint returns sold sheds with pickup_date data for client-side filtering."""
        url = reverse("inventory_explorer_data")
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        data = resp.json()

        sold_sheds = {s["serial"]: s for s in data["sheds"] if s["status"] == "sold"}
        self.assertIn("SOLD-2024-02", sold_sheds)
        self.assertIn("SOLD-2023-06", sold_sheds)

        # Verify pickup_year/pickup_month are present for client-side date filtering
        self.assertEqual(sold_sheds["SOLD-2024-02"]["pickup_year"], 2024)
        self.assertEqual(sold_sheds["SOLD-2024-02"]["pickup_month"], 2)
        self.assertEqual(sold_sheds["SOLD-2023-06"]["pickup_year"], 2023)
        self.assertEqual(sold_sheds["SOLD-2023-06"]["pickup_month"], 6)

    def test_sold_scope_displays_customer_and_pickup_columns(self):
        response = self.client.get(reverse("inventory_explorer"), {"scope": "sold"})
        self.assertEqual(response.status_code, 200)
        html = response.content.decode("utf-8")
        self.assertIn("Customer Code", html)
        self.assertIn("Pickup Date", html)

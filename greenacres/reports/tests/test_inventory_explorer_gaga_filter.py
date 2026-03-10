# reports/tests/test_inventory_explorer_gaga_filter.py
"""
Tests for filtering pipeline and both scopes to GAGA customer codes only.
"""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from inventory.models import Shed

from reports.querying.inventory_explorer import ExplorerParams, build_queryset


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

        # Should not include any other statuses
        self.assertNotIn("TO-GAGA1", serials)
        self.assertNotIn("TO-OTHER1", serials)
        self.assertNotIn("ORD-GAGA1", serials)
        self.assertNotIn("ORD-OTHER1", serials)
        self.assertNotIn("SOLD-GAGA1", serials)

        # Total should be 3 (all INVENTORY sheds)
        self.assertEqual(qs.count(), 3)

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

        # Total should be 7 (3 inventory + 4 GAGA pipeline)
        self.assertEqual(qs.count(), 7)

    def test_sold_scope_includes_all_sold_sheds(self):
        """Sold scope should show all SOLD sheds, regardless of customer code."""
        params = ExplorerParams(scope="sold")
        qs = build_queryset(params)
        serials = list(qs.values_list("serial", flat=True))

        # Should include sold sheds
        self.assertIn("SOLD-GAGA1", serials)

        # Should not include any other statuses
        self.assertNotIn("INV-GAGA1", serials)
        self.assertNotIn("TO-GAGA1", serials)
        self.assertNotIn("ORD-GAGA1", serials)

        # Total should be 1
        self.assertEqual(qs.count(), 1)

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
        """Integration test: inventory_explorer view with pipeline scope."""
        url = reverse("inventory_explorer")
        resp = self.client.get(url, {"scope": "pipeline"})
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode("utf-8")

        # Should show GAGA pipeline sheds
        self.assertIn("TO-GAGA1", html)
        self.assertIn("TO-GAGA2", html)
        self.assertIn("TO-GAGA3", html)
        self.assertIn("ORD-GAGA1", html)

        # Should NOT show non-GAGA pipeline sheds
        self.assertNotIn("TO-OTHER1", html)
        self.assertNotIn("ORD-OTHER1", html)

    def test_inventory_explorer_view_with_both_scope(self):
        """Integration test: inventory_explorer view with both scope."""
        url = reverse("inventory_explorer")
        resp = self.client.get(url, {"scope": "both"})
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode("utf-8")

        # Should show all inventory sheds
        self.assertIn("INV-GAGA1", html)
        self.assertIn("INV-OTHER1", html)
        self.assertIn("INV-NONE", html)

        # Should show GAGA pipeline sheds
        self.assertIn("TO-GAGA1", html)
        self.assertIn("ORD-GAGA1", html)

        # Should NOT show non-GAGA pipeline sheds
        self.assertNotIn("TO-OTHER1", html)
        self.assertNotIn("ORD-OTHER1", html)

    def test_inventory_explorer_view_with_inventory_scope(self):
        """Integration test: inventory_explorer view with inventory scope."""
        url = reverse("inventory_explorer")
        resp = self.client.get(url, {"scope": "inventory"})
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode("utf-8")

        # Should show all inventory sheds
        self.assertIn("INV-GAGA1", html)
        self.assertIn("INV-OTHER1", html)
        self.assertIn("INV-NONE", html)

        # Should NOT show pipeline sheds
        self.assertNotIn("TO-GAGA1", html)
        self.assertNotIn("TO-OTHER1", html)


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
        response = self.client.get(reverse("inventory_explorer"), {"scope": "sold", "year": "2024", "month": "2"})
        self.assertEqual(response.status_code, 200)
        html = response.content.decode("utf-8")
        self.assertIn("SOLD-2024-02", html)
        self.assertNotIn("SOLD-2023-06", html)

    def test_sold_scope_displays_customer_and_pickup_columns(self):
        response = self.client.get(reverse("inventory_explorer"), {"scope": "sold"})
        self.assertEqual(response.status_code, 200)
        html = response.content.decode("utf-8")
        self.assertIn("Customer Code", html)
        self.assertIn("Pickup Date", html)

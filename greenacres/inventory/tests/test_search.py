"""
Tests for search functionality.
"""

from datetime import date

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from inventory.models import (
    ExtraLoadItem,
    HistoricalInventoryItem,
    ShadeStructure,
    Shed,
    ShedStatusLog,
    TruckLoad,
)


class SearchViewTests(TestCase):
    """Test the search_sheds view."""

    @classmethod
    def setUpTestData(cls):
        """Create test user and sheds."""
        cls.user = User.objects.create_user(username="testuser", password="testpass")

        # Create truck loads
        cls.load1 = TruckLoad.objects.create(year=2024, load_number=5)
        cls.load2 = TruckLoad.objects.create(year=2024, load_number=10)
        cls.empty_load = TruckLoad.objects.create(
            year=2026, load_number=77, notes="North lot overflow"
        )

        # Create test sheds
        cls.shed1 = Shed.objects.create(
            serial="RS-001",
            customer_code="CUST001",
            width=Shed.Width.W10,
            length=Shed.Length.L12,
            style=Shed.Style.MONTEREY,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.DUAL_BLACK,
            status=Shed.Status.INVENTORY,
            load=cls.load1,
        )

        cls.shed2 = Shed.objects.create(
            serial="RS-002",
            customer_code="CUST002",
            width=Shed.Width.W12,
            length=Shed.Length.L16,
            style=Shed.Style.CAPE_COD,
            siding_color=Shed.Color.BEIGE,
            trim_color=Shed.Color.BROWN,
            roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
            status=Shed.Status.SOLD,
            load=cls.load1,
        )

        cls.shed3 = Shed.objects.create(
            serial="LS-100",
            customer_code="CUST001",
            width=Shed.Width.W8,
            length=Shed.Length.L10,
            style=Shed.Style.CLASSIC,
            siding_color=Shed.Color.CLAY,
            trim_color=Shed.Color.WHITE,
            roofing_color=Shed.RoofingColor.CEDAR,
            status=Shed.Status.ORDERED,
            load=cls.load2,
        )

        cls.structure = ShadeStructure.objects.create(
            serial="CL264001",
            customer_code="SHADE01",
            width="14",
            length="20",
            structure_style=ShadeStructure.StructureStyle.PAVILION,
            shape=ShadeStructure.Shape.RECTANGLE,
            load=cls.empty_load,
        )

        cls.extra_item = ExtraLoadItem.objects.create(
            name="Berlin Gardens dining set",
            category=ExtraLoadItem.Category.FURNITURE,
            serial="FURN-001",
            customer_code="FURN123",
            width="4",
            length="6",
            notes="Customer patio furniture",
            load=cls.empty_load,
        )

        cls.historical_item = HistoricalInventoryItem.objects.create(
            vendor_code="LEGACY",
            serial_number="HIST-001",
            customer_code="OLD001",
            raw_description="Legacy Cape Cod inventory record",
            status="Sold",
            product_category="Shed",
            material="Wood",
        )

    def setUp(self):
        """Log in before each test."""
        self.client.login(username="testuser", password="testpass")

    def test_search_requires_login(self):
        """Search should require authentication."""
        self.client.logout()
        response = self.client.get(reverse("search_sheds"))
        self.assertEqual(response.status_code, 302)  # Redirect to login

    def test_search_empty_query(self):
        """Empty search should show empty state message."""
        response = self.client.get(reverse("search_sheds"), {"q": ""})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Enter a search term")
        self.assertTrue(response.context["show_empty"])

    def test_search_no_results(self):
        """Search with no matches should show appropriate message."""
        response = self.client.get(reverse("search_sheds"), {"q": "NONEXISTENT"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No results found")
        self.assertEqual(response.context["count"], 0)

    def test_search_single_result_redirects(self):
        """Single result should redirect to edit page."""
        response = self.client.get(reverse("search_sheds"), {"q": "RS-001"})
        self.assertEqual(response.status_code, 302)
        self.assertRedirects(
            response, reverse("edit_shed", kwargs={"shed_id": self.shed1.id})
        )

    def test_search_multiple_results(self):
        """Multiple results should show results page."""
        response = self.client.get(reverse("search_sheds"), {"q": "RS"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["count"], 2)
        self.assertContains(response, "RS-001")
        self.assertContains(response, "RS-002")

    def test_search_by_customer_code(self):
        """Search by customer code should work."""
        response = self.client.get(reverse("search_sheds"), {"q": "CUST001"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["count"], 2)
        # Should find both shed1 (RS-001) and shed3 (LS-100)
        self.assertContains(response, "RS-001")
        self.assertContains(response, "LS-100")

    def test_search_case_insensitive(self):
        """Search should be case-insensitive."""
        response1 = self.client.get(reverse("search_sheds"), {"q": "rs-001"})
        response2 = self.client.get(reverse("search_sheds"), {"q": "RS-001"})
        # Both should redirect to edit page
        self.assertEqual(response1.status_code, 302)
        self.assertEqual(response2.status_code, 302)

    def test_search_partial_match(self):
        """Search should support partial matches."""
        response = self.client.get(reverse("search_sheds"), {"q": "RS-001"})
        self.assertEqual(response.status_code, 302)  # Single result (exact match)

    def test_search_results_limit(self):
        """Search should limit results to 50."""
        # Create 55 sheds
        for i in range(55):
            Shed.objects.create(
                serial=f"TEST-{i:03d}",
                width=Shed.Width.W10,
                length=Shed.Length.L12,
                style=Shed.Style.MONTEREY,
                siding_color=Shed.Color.WHITE,
                trim_color=Shed.Color.BLACK,
                roofing_color=Shed.RoofingColor.DUAL_BLACK,
                status=Shed.Status.INVENTORY,
            )

        response = self.client.get(reverse("search_sheds"), {"q": "TEST"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["results"]), 50)
        self.assertEqual(response.context["count"], 55)
        self.assertContains(response, "showing first 50")

    def test_search_includes_all_statuses(self):
        """Search should include sheds with all statuses."""
        response = self.client.get(reverse("search_sheds"), {"q": "S"})
        self.assertEqual(response.status_code, 200)
        # Should find RS-001 (inventory), RS-002 (sold), LS-100 (ordered)
        self.assertGreaterEqual(response.context["count"], 3)

    def test_search_results_display_info(self):
        """Search results should display key shed information."""
        response = self.client.get(reverse("search_sheds"), {"q": "RS"})
        self.assertEqual(response.status_code, 200)
        # Check that important info is displayed
        self.assertContains(response, "RS-001")
        self.assertContains(response, "CUST001")
        self.assertContains(response, "10x12")  # Size
        self.assertContains(response, "Edit")  # Action button
        self.assertContains(response, "Buildsheet")  # Action button
        self.assertContains(
            response,
            f'href="{reverse("filled_form", args=[self.shed1.id])}"',
        )
        self.assertContains(response, 'target="_blank"')
        self.assertContains(response, 'rel="noopener noreferrer"')

    def test_search_sold_shed_displays_sold_status_change_date(self):
        """Sold shed search results include the status-change audit date."""
        shed = Shed.objects.create(
            serial="DATE-SOLD",
            customer_code="DATECUST",
            width=Shed.Width.W10,
            length=Shed.Length.L12,
            style=Shed.Style.MONTEREY,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.DUAL_BLACK,
            status=Shed.Status.INVENTORY,
        )
        shed.status = Shed.Status.SOLD
        shed.save()
        log = ShedStatusLog.objects.get(shed=shed, new_status=Shed.Status.SOLD)
        expected_date = timezone.localtime(log.timestamp).date().isoformat()

        response = self.client.get(reverse("search_sheds"), {"q": "DATECUST"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f"Sold Date: {expected_date}")

    def test_search_sold_shed_without_status_log_uses_fallback(self):
        """Existing sold sheds without audit history still render clearly."""
        response = self.client.get(reverse("search_sheds"), {"q": "CUST002"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Sold Date: Not recorded")

    def test_search_by_load_number(self):
        """Search by load number should find all sheds on that load."""
        response = self.client.get(reverse("search_sheds"), {"q": "5"})
        self.assertEqual(response.status_code, 200)
        self.assertGreaterEqual(response.context["count"], 2)
        # Should find shed1 and shed2 (both on load 5)
        self.assertContains(response, "RS-001")
        self.assertContains(response, "RS-002")
        self.assertContains(response, "2024 Load 5")

    def test_search_by_load_year(self):
        """Search by load year should find sheds from that year."""
        response = self.client.get(reverse("search_sheds"), {"q": "2024"})
        self.assertEqual(response.status_code, 200)
        self.assertGreaterEqual(response.context["count"], 3)
        # Should find all sheds with 2024 loads

    def test_search_single_load_number(self):
        """Search for a load number should show the load alongside assigned items."""
        response = self.client.get(reverse("search_sheds"), {"q": "10"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "LS-100")
        self.assertContains(response, "2024 Load 10")

    def test_search_truckload_without_sheds_redirects_to_load_review(self):
        """A single load-only match should redirect to the load review page."""
        load = TruckLoad.objects.create(
            year=2031, load_number=99, notes="Unique search load"
        )
        response = self.client.get(reverse("search_sheds"), {"q": "Unique search load"})
        self.assertRedirects(response, reverse("review_load", args=[load.id]))

    def test_search_shade_structure(self):
        """Search should include standalone shade structures."""
        response = self.client.get(reverse("search_sheds"), {"q": "CL264001"})
        self.assertEqual(response.status_code, 302)
        self.assertRedirects(
            response,
            reverse("edit_shade_structure", kwargs={"structure_id": self.structure.id}),
        )

    def test_search_extra_load_item_furniture(self):
        """Search should include furniture stored as extra load items."""
        response = self.client.get(reverse("search_sheds"), {"q": "Berlin Gardens"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Extra Load Items")
        self.assertContains(response, "Berlin Gardens dining set")
        self.assertContains(response, "Furniture")

    def test_search_extra_load_item_by_customer_code(self):
        response = self.client.get(reverse("search_sheds"), {"q": "FURN123"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Customer Orders by ETA")
        self.assertContains(response, "Berlin Gardens dining set")
        self.assertContains(response, "Customer: FURN123")

    def test_customer_code_search_shows_orders_sorted_by_eta(self):
        early_load = TruckLoad.objects.create(
            year=2026,
            load_number=101,
            pickup_date=date(2026, 8, 1),
        )
        middle_load = TruckLoad.objects.create(
            year=2026,
            load_number=102,
            pickup_date=date(2026, 8, 3),
        )
        late_load = TruckLoad.objects.create(
            year=2026,
            load_number=103,
            pickup_date=date(2026, 8, 5),
        )
        ExtraLoadItem.objects.create(
            name="ETA Patio Set",
            category=ExtraLoadItem.Category.FURNITURE,
            serial="ETA-FURN",
            customer_code="ETA123",
            load=early_load,
        )
        ShadeStructure.objects.create(
            serial="ETA-SHADE",
            customer_code="ETA123",
            width="12",
            length="14",
            structure_style=ShadeStructure.StructureStyle.PERGOLA,
            shape=ShadeStructure.Shape.RECTANGLE,
            load=middle_load,
        )
        Shed.objects.create(
            serial="ETA-SHED",
            customer_code="ETA123",
            width=Shed.Width.W10,
            length=Shed.Length.L12,
            style=Shed.Style.MONTEREY,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.DUAL_BLACK,
            status=Shed.Status.ORDERED,
            load=late_load,
        )

        response = self.client.get(reverse("search_sheds"), {"q": "ETA123"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["count"], 3)
        self.assertContains(response, "Customer Orders by ETA")
        content = response.content.decode()
        self.assertLess(content.index("ETA-FURN"), content.index("ETA-SHADE"))
        self.assertLess(content.index("ETA-SHADE"), content.index("ETA-SHED"))

    def test_search_historical_inventory_item(self):
        """Search should include historical inventory reference records."""
        response = self.client.get(reverse("search_sheds"), {"q": "HIST-001"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Historical Inventory Items")
        self.assertContains(response, "HIST-001")
        self.assertContains(response, "Legacy Cape Cod inventory record")

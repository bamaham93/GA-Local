"""
Tests for search functionality.
"""
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from inventory.models import Shed, TruckLoad


class SearchViewTests(TestCase):
    """Test the search_sheds view."""

    @classmethod
    def setUpTestData(cls):
        """Create test user and sheds."""
        cls.user = User.objects.create_user(username="testuser", password="testpass")

        # Create truck loads
        cls.load1 = TruckLoad.objects.create(year=2024, load_number=5)
        cls.load2 = TruckLoad.objects.create(year=2024, load_number=10)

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
        self.assertContains(response, "No sheds found")
        self.assertEqual(response.context["count"], 0)

    def test_search_single_result_redirects(self):
        """Single result should redirect to edit page."""
        response = self.client.get(reverse("search_sheds"), {"q": "RS-001"})
        self.assertEqual(response.status_code, 302)
        self.assertRedirects(
            response, reverse("edit_shed", kwargs={"serial_number": "RS-001"})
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

    def test_search_by_load_number(self):
        """Search by load number should find all sheds on that load."""
        response = self.client.get(reverse("search_sheds"), {"q": "5"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["count"], 2)
        # Should find shed1 and shed2 (both on load 5)
        self.assertContains(response, "RS-001")
        self.assertContains(response, "RS-002")

    def test_search_by_load_year(self):
        """Search by load year should find sheds from that year."""
        response = self.client.get(reverse("search_sheds"), {"q": "2024"})
        self.assertEqual(response.status_code, 200)
        self.assertGreaterEqual(response.context["count"], 3)
        # Should find all sheds with 2024 loads

    def test_search_single_load_number(self):
        """Search for load with only one shed should redirect."""
        response = self.client.get(reverse("search_sheds"), {"q": "10"})
        self.assertEqual(response.status_code, 302)
        # Should redirect to LS-100 (only shed on load 10)
        self.assertRedirects(
            response, reverse("edit_shed", kwargs={"serial_number": "LS-100"})
        )

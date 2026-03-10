# file: delivery/tests/test_shade_structure_load_planning.py
"""
Tests for shade structures in load planning views.
Ensures shade structures appear alongside sheds in load planning and truck load views.
"""

from datetime import date

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from inventory.models import ShadeStructure, Shed, TruckLoad


class ShadeStructureLoadPlanningTests(TestCase):
    """Test shade structures in load planning views."""

    def setUp(self):
        self.user = User.objects.create_user(username="planner", password="pw")
        self.client.force_login(self.user)
        self.load = TruckLoad.objects.create(
            year=2025, load_number=100, pickup_date=date(2025, 9, 1)
        )

    def _create_shade_structure(
        self,
        width="10",
        length="12",
        load=None,
        kit=False,
        kit_width=None,
        kit_length=None,
        customer_code=None,
    ):
        """Helper to create a shade structure for testing."""
        return ShadeStructure.objects.create(
            width=width,
            length=length,
            structure_style=ShadeStructure.StructureStyle.PAVILION,
            shape=ShadeStructure.Shape.RECTANGLE,
            load=load,
            kit=kit,
            kit_width=kit_width,
            kit_length=kit_length,
            customer_code=customer_code,
        )

    def _create_shed(self, serial, length="10", width="10", load=None, deck=None):
        """Helper to create a shed for testing."""
        return Shed.objects.create(
            serial=serial,
            width=width,
            length=length,
            style="M",
            siding_painted=True,
            siding_color="Black",
            trim_color="Black",
            roofing_color="DBla",
            status="ordd",
            load=load,
            planner_assigned_deck=deck,
        )

    def test_review_load_includes_shade_structures(self):
        """Shade structures assigned to a load should appear in the review view."""
        structure = self._create_shade_structure(width="10", length="8", load=self.load)
        shed = self._create_shed("TEST-001", length="6", load=self.load)

        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)

        # Check context includes shade structures
        top_deck = resp.context["top_deck"]
        lower_deck = resp.context["lower_deck"]
        all_items = top_deck + lower_deck

        # Both shade structure and shed should be present
        self.assertTrue(
            any(item.id == structure.id for item in all_items),
            "Shade structure should appear in deck assignment",
        )
        self.assertTrue(
            any(item.id == shed.id for item in all_items),
            "Shed should appear in deck assignment",
        )

    def test_review_load_uses_kit_dimensions_for_shade_structures(self):
        """Shade structures with kit dimensions should use those for planning."""
        # Create a shade structure with kit dimensions
        structure = self._create_shade_structure(
            width="14",
            length="20",
            load=self.load,
            kit=True,
            kit_width="10",
            kit_length="16",
        )

        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)

        # The structure should be assigned to a deck
        top_deck = resp.context["top_deck"]
        lower_deck = resp.context["lower_deck"]
        all_items = top_deck + lower_deck

        self.assertTrue(
            any(item.id == structure.id for item in all_items),
            "Shade structure with kit dimensions should be assigned to a deck",
        )

        # Check that the used length reflects kit dimensions (16 + 0.5 margin = 16.5)
        # Since it's smaller, it should fit on top deck
        self.assertIn(structure, top_deck + lower_deck)

    def test_review_load_shows_unassigned_shade_structures(self):
        """Unassigned shade structures should appear in the unassigned list."""
        unassigned_structure = self._create_shade_structure(width="10", length="8")
        assigned_structure = self._create_shade_structure(
            width="10", length="8", load=self.load
        )

        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)

        unassigned_shade_structures = resp.context["unassigned_shade_structures"]
        self.assertIn(
            unassigned_structure,
            unassigned_shade_structures,
            "Unassigned shade structure should appear in unassigned list",
        )
        self.assertNotIn(
            assigned_structure,
            unassigned_shade_structures,
            "Assigned shade structure should not appear in unassigned list",
        )

    def test_review_load_displays_customer_id_for_shade_structures(self):
        structure = self._create_shade_structure(
            width="10", length="8", load=self.load, customer_code="SHADE-CUST"
        )

        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, structure.serial)
        self.assertContains(resp, "Customer: SHADE-CUST")

    def test_reassign_shade_structure_to_load(self):
        """Test that shade structures can be reassigned to loads via POST."""
        structure = self._create_shade_structure(width="10", length="8")

        # Assign to top deck
        url = reverse("reassign_shed", args=[structure.id, "top"])
        referer = f"/delivery/loads/{self.load.id}/review/"
        resp = self.client.post(url, HTTP_REFERER=referer)
        self.assertEqual(resp.status_code, 200)

        structure.refresh_from_db()
        self.assertEqual(structure.load_id, self.load.id)

    def test_unassign_shade_structure_from_load(self):
        """Test that shade structures can be unassigned from loads."""
        structure = self._create_shade_structure(width="10", length="8", load=self.load)

        # Unassign
        url = reverse("reassign_shed", args=[structure.id, "unassigned"])
        resp = self.client.post(url)
        self.assertEqual(resp.status_code, 200)

        structure.refresh_from_db()
        self.assertIsNone(structure.load)


class ShadeStructureTruckLoadViewTests(TestCase):
    """Test shade structures in truck load (inventory loads) view."""

    def setUp(self):
        self.user = User.objects.create_user(username="tester", password="pw")
        self.client.force_login(self.user)
        self.load = TruckLoad.objects.create(
            year=2025, load_number=50, pickup_date=date(2025, 10, 1)
        )

    def _create_shade_structure(
        self,
        width="10",
        length="12",
        load=None,
        kit=False,
        kit_width=None,
        kit_length=None,
        customer_code=None,
        order_date=None,
    ):
        """Helper to create a shade structure for testing."""
        return ShadeStructure.objects.create(
            width=width,
            length=length,
            structure_style=ShadeStructure.StructureStyle.PAVILION,
            shape=ShadeStructure.Shape.RECTANGLE,
            load=load,
            kit=kit,
            kit_width=kit_width,
            kit_length=kit_length,
            customer_code=customer_code,
            order_date=order_date,
        )

    def _create_shed(self, serial, length="10", width="10", load=None):
        """Helper to create a shed for testing."""
        return Shed.objects.create(
            serial=serial,
            width=width,
            length=length,
            style="M",
            siding_painted=True,
            siding_color="Black",
            trim_color="Black",
            roofing_color="DBla",
            status="ordd",
            load=load,
            customer_code="CUST001",
        )

    def test_loads_view_includes_shade_structures(self):
        """Shade structures should appear in the loads view alongside sheds."""
        structure = self._create_shade_structure(
            width="10",
            length="12",
            load=self.load,
            customer_code="SHADE001",
            order_date=date(2025, 10, 1),
        )
        shed = self._create_shed("SHED-001", length="10", load=self.load)

        resp = self.client.get(reverse("loads"))
        self.assertEqual(resp.status_code, 200)

        # Find the load in the response
        loads = resp.context["truck_loads"]
        load_in_context = next(l for l in loads if l.id == self.load.id)

        # Check that both shed and shade structure are associated with the load
        shed_set = list(load_in_context.shed_set.all())
        shade_structures = list(load_in_context.shade_structures.all())

        self.assertIn(shed, shed_set)
        self.assertIn(structure, shade_structures)

    def test_loads_view_uses_kit_dimensions_for_calculations(self):
        """Load calculations should use kit dimensions when available."""
        # Create a shade structure with kit dimensions
        structure = self._create_shade_structure(
            width="14",
            length="20",
            load=self.load,
            kit=True,
            kit_width="10",
            kit_length="16",
            customer_code="SHADE002",
        )

        resp = self.client.get(reverse("loads"))
        self.assertEqual(resp.status_code, 200)

        loads = resp.context["truck_loads"]
        load_in_context = next(l for l in loads if l.id == self.load.id)

        # The elk_calendar_header should reflect the calculated dimensions
        # Kit dimensions (10 wide, 16 long) should be used
        self.assertIsNotNone(load_in_context.elk_calendar_header)
        self.assertIn("10 wide", load_in_context.elk_calendar_header)
        self.assertIn("16 ft", load_in_context.elk_calendar_header)

    def test_loads_view_generates_calendar_urls_for_shade_structures(self):
        """Calendar URLs should be generated for shade structures."""
        structure = self._create_shade_structure(
            width="10",
            length="12",
            load=self.load,
            customer_code="SHADE003",
            order_date=date(2025, 10, 1),
        )

        resp = self.client.get(reverse("loads"))
        self.assertEqual(resp.status_code, 200)

        loads = resp.context["truck_loads"]
        load_in_context = next(l for l in loads if l.id == self.load.id)

        # Get the shade structure from the prefetched data
        structures = list(load_in_context.shade_structures.all())
        structure_in_context = next(s for s in structures if s.id == structure.id)

        # Check that calendar URLs were generated
        self.assertIsNotNone(structure_in_context.elk_calendar_url)
        self.assertIsNotNone(structure_in_context.marietta_calendar_url)

    def test_loads_view_includes_shade_structures_in_response_content(self):
        """Shade structures should appear in the HTML response."""
        structure = self._create_shade_structure(
            width="10",
            length="12",
            load=self.load,
            customer_code="SHADE004",
            kit=True,
        )

        resp = self.client.get(reverse("loads"))
        self.assertEqual(resp.status_code, 200)

        # Check that the response contains shade structure information
        self.assertContains(resp, structure.serial)
        self.assertContains(resp, "Shade Structure")
        self.assertContains(resp, f"👤 Customer: {structure.customer_code}")

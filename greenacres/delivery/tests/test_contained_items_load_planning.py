# file: delivery/tests/test_contained_items_load_planning.py
"""
Tests for contained items (kit sheds/shade structures inside built sheds) in load planning.
Ensures items with contained_in_shed relationship are displayed properly.
"""

from datetime import date
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from inventory.models import Shed, ShadeStructure, ShedOption, TruckLoad


class ContainedItemsLoadPlanningTests(TestCase):
    """Test contained items (kits/shade structures) in load planning views."""

    def setUp(self):
        self.user = User.objects.create_user(username="planner", password="pw")
        self.client.force_login(self.user)
        self.load = TruckLoad.objects.create(
            year=2025, load_number=100, pickup_date=date(2025, 9, 1)
        )
        # Create the kit option for testing
        self.kit_option = ShedOption.objects.create(name="Kit", code="SOBOS")

    def _create_shed(
        self,
        serial,
        length="10",
        width="10",
        load=None,
        deck=None,
        is_kit=False,
        kit_length=None,
        kit_width=None,
        contained_in_shed=None,
    ):
        """Helper to create a shed for testing."""
        shed = Shed.objects.create(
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
            kit_length=kit_length,
            kit_width=kit_width,
            contained_in_shed=contained_in_shed,
        )
        if is_kit:
            shed.options.add(self.kit_option)
        return shed

    def _create_shade_structure(
        self,
        serial,
        width="10",
        length="12",
        load=None,
        kit=False,
        kit_width=None,
        kit_length=None,
        contained_in_shed=None,
    ):
        """Helper to create a shade structure for testing."""
        return ShadeStructure.objects.create(
            serial=serial,
            width=width,
            length=length,
            structure_style="PAV",
            shape="RECT",
            load=load,
            kit=kit,
            kit_width=kit_width,
            kit_length=kit_length,
            contained_in_shed=contained_in_shed,
        )

    def test_kit_shed_contained_in_built_shed_not_listed_separately(self):
        """Kit shed with contained_in_shed set should not appear in main lists."""
        # Create a built shed on the load
        built_shed = self._create_shed(
            "BUILT-001",
            width="12",
            length="16",
            load=self.load,
        )
        
        # Create a kit shed contained within the built shed
        kit_shed = self._create_shed(
            "KIT-001",
            width="8",
            length="10",
            load=self.load,
            is_kit=True,
            kit_length="6",
            contained_in_shed=built_shed,
        )

        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)

        # The built shed should be in one of the decks
        top_deck = resp.context["top_deck"]
        lower_deck = resp.context["lower_deck"]
        all_items = top_deck + lower_deck
        
        self.assertIn(built_shed, all_items, "Built shed should be on a deck")
        self.assertNotIn(kit_shed, all_items, "Contained kit shed should NOT be on a deck separately")

    def test_shade_structure_contained_in_built_shed_not_listed_separately(self):
        """Shade structure with contained_in_shed set should not appear in main lists."""
        # Create a built shed on the load
        built_shed = self._create_shed(
            "BUILT-002",
            width="12",
            length="20",
            load=self.load,
        )
        
        # Create a shade structure contained within the built shed
        shade = self._create_shade_structure(
            "SHADE-001",
            width="8",
            length="10",
            load=self.load,
            kit=True,
            kit_length="6",
            contained_in_shed=built_shed,
        )

        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)

        # The built shed should be in one of the decks
        top_deck = resp.context["top_deck"]
        lower_deck = resp.context["lower_deck"]
        all_items = top_deck + lower_deck
        
        self.assertIn(built_shed, all_items, "Built shed should be on a deck")
        self.assertNotIn(shade, all_items, "Contained shade structure should NOT be on a deck separately")

    def test_contained_items_displayed_in_template(self):
        """Template should display contained items as nested under container shed."""
        # Create a built shed on the load
        built_shed = self._create_shed(
            "BUILT-003",
            width="12",
            length="16",
            load=self.load,
        )
        
        # Create a kit shed and shade structure contained within the built shed
        kit_shed = self._create_shed(
            "KIT-002",
            width="8",
            length="10",
            load=self.load,
            is_kit=True,
            kit_length="6",
            contained_in_shed=built_shed,
        )
        
        shade = self._create_shade_structure(
            "SHADE-002",
            width="8",
            length="10",
            load=self.load,
            kit=True,
            kit_length="5",
            contained_in_shed=built_shed,
        )

        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)

        # Check that all items are mentioned in the response
        content = resp.content.decode('utf-8')
        self.assertIn("BUILT-003", content)
        self.assertIn("KIT-002", content)
        self.assertIn("SHADE-002", content)
        
        # Check for badges indicating containment
        self.assertIn("Contained Kit", content)
        self.assertIn("Contained Shade Structure", content)

    def test_unassigned_contained_items_not_shown(self):
        """Unassigned items with contained_in_shed should not appear in unassigned lists."""
        # Create a built shed on the load
        built_shed = self._create_shed(
            "BUILT-004",
            width="12",
            length="16",
            load=self.load,
        )
        
        # Create an unassigned kit shed contained within the built shed
        kit_shed = self._create_shed(
            "KIT-003",
            width="8",
            length="10",
            is_kit=True,
            kit_length="6",
            contained_in_shed=built_shed,  # Note: not on load, but contained
        )
        
        # Create a normal unassigned shed
        normal_shed = self._create_shed(
            "NORMAL-001",
            width="10",
            length="12",
        )

        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)

        unassigned_sheds = resp.context["unassigned_sheds"]
        
        self.assertNotIn(kit_shed, unassigned_sheds, "Contained kit should not be in unassigned list")
        self.assertIn(normal_shed, unassigned_sheds, "Normal unassigned shed should be in unassigned list")

    def test_container_shed_length_not_affected_by_contained_items(self):
        """Container shed's effective length should not include contained items' length."""
        # Create a built shed on the load
        built_shed = self._create_shed(
            "BUILT-005",
            width="10",
            length="8",  # Small enough for top deck
            load=self.load,
        )
        
        # Create a kit shed contained within the built shed with its own dimensions
        kit_shed = self._create_shed(
            "KIT-004",
            width="8",
            length="10",
            load=self.load,
            is_kit=True,
            kit_length="6",
            contained_in_shed=built_shed,
        )

        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)

        # Built shed should use only its own length (8 + 0.5 margin = 8.5)
        # Kit shed's length should NOT be added
        top_used = resp.context["top_used"]
        self.assertEqual(top_used, Decimal("8.5"), "Only container shed length should count")

    def test_multiple_items_contained_in_same_shed(self):
        """Multiple items can be contained in the same built shed."""
        # Create a built shed on the load
        built_shed = self._create_shed(
            "BUILT-006",
            width="12",
            length="20",
            load=self.load,
        )
        
        # Create multiple items contained within the built shed
        kit_shed_1 = self._create_shed(
            "KIT-005",
            width="8",
            length="10",
            load=self.load,
            is_kit=True,
            kit_length="6",
            contained_in_shed=built_shed,
        )
        
        kit_shed_2 = self._create_shed(
            "KIT-006",
            width="8",
            length="10",
            load=self.load,
            is_kit=True,
            kit_length="5",
            contained_in_shed=built_shed,
        )
        
        shade = self._create_shade_structure(
            "SHADE-003",
            width="8",
            length="10",
            load=self.load,
            kit=True,
            kit_length="4",
            contained_in_shed=built_shed,
        )

        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)

        # All items should be mentioned in the response
        content = resp.content.decode('utf-8')
        self.assertIn("BUILT-006", content)
        self.assertIn("KIT-005", content)
        self.assertIn("KIT-006", content)
        self.assertIn("SHADE-003", content)

    def test_kit_shed_can_be_container_for_another_item(self):
        """A kit shed itself can be a container for other items (edge case)."""
        # Create a kit shed on the load
        kit_shed = self._create_shed(
            "KIT-007",
            width="12",
            length="16",
            load=self.load,
            is_kit=True,
            kit_length="12",
        )
        
        # Create another item contained within the kit shed
        nested_kit = self._create_shed(
            "KIT-008",
            width="6",
            length="8",
            load=self.load,
            is_kit=True,
            kit_length="4",
            contained_in_shed=kit_shed,
        )

        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)

        top_deck = resp.context["top_deck"]
        lower_deck = resp.context["lower_deck"]
        all_items = top_deck + lower_deck
        
        self.assertIn(kit_shed, all_items, "Container kit shed should be on a deck")
        self.assertNotIn(nested_kit, all_items, "Nested kit should NOT be on a deck separately")

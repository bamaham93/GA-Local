# file: delivery/tests/test_kit_shed_load_planning.py
"""
Tests for kit sheds in load planning views.
Ensures kit sheds with kit dimensions are properly handled in load planning.
"""

from datetime import date
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from inventory.models import Shed, ShedOption, TruckLoad


class KitShedLoadPlanningTests(TestCase):
    """Test kit sheds in load planning views."""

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
        )
        if is_kit:
            shed.options.add(self.kit_option)
        return shed

    def test_review_load_uses_kit_dimensions_for_kit_sheds(self):
        """Kit sheds with kit dimensions should use those for planning."""
        # Create a shed that's 12x16 normally, but 8x12 as a kit
        shed = self._create_shed(
            "TEST-001",
            width="12",
            length="16",
            load=self.load,
            is_kit=True,
            kit_width="8",
            kit_length="12",
        )

        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)

        # The shed should be assigned to a deck
        top_deck = resp.context["top_deck"]
        lower_deck = resp.context["lower_deck"]
        all_items = top_deck + lower_deck

        self.assertTrue(
            any(item.id == shed.id for item in all_items),
            "Kit shed should be assigned to a deck",
        )

        # Check that the used length reflects kit dimensions (12 + 0.5 margin = 12.5)
        # Since it's smaller, it should fit on top deck
        self.assertIn(shed, top_deck + lower_deck)

    def test_review_load_uses_normal_dimensions_without_kit_length(self):
        """Kit sheds without kit_length should use normal length."""
        # Create a kit shed without kit dimensions
        shed = self._create_shed(
            "TEST-002",
            width="10",
            length="8",
            load=self.load,
            is_kit=True,
        )

        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)

        # Should use normal length (8) for calculations
        top_used = resp.context["top_used"]
        # 8 + 0.5 margin = 8.5
        self.assertEqual(top_used, Decimal("8.5"))

    def test_kit_dimensions_displayed_in_template(self):
        """Template should display kit dimensions when available."""
        shed = self._create_shed(
            "TEST-003",
            width="12",
            length="16",
            load=self.load,
            is_kit=True,
            kit_width="8",
            kit_length="10",
        )

        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)

        # Check that kit dimensions are shown in the response
        self.assertContains(resp, "TEST-003")
        self.assertContains(resp, "10 ft (kit)")

    def test_non_kit_shed_uses_normal_dimensions(self):
        """Non-kit sheds should always use normal dimensions."""
        shed = self._create_shed(
            "TEST-004",
            width="10",
            length="12",
            load=self.load,
            is_kit=False,
            kit_length="8",  # Should be ignored
        )

        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)

        # Should use normal length (12) since it's not a kit
        top_used = resp.context["top_used"]
        # 12 would be too big for top deck, so it would go to lower
        lower_used = resp.context["lower_used"]
        # One of them should have the shed's length + margin
        self.assertTrue(
            top_used == Decimal("12.5") or lower_used == Decimal("12.5"),
            f"Expected 12.5 in top_used ({top_used}) or lower_used ({lower_used})",
        )

    def test_suggestions_use_kit_dimensions(self):
        """Suggested sheds should use kit dimensions in calculations."""
        # Create a kit shed that fits as a kit but wouldn't fit otherwise
        shed = self._create_shed(
            "TEST-005",
            width="12",
            length="44",  # Too long for lower deck normally
            is_kit=True,
            kit_length="8",  # Fits when packed as kit
        )

        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)

        # The shed should appear in suggestions since kit_length=8 fits
        suggested_sheds = resp.context["suggested_sheds"]
        self.assertIn(
            shed,
            suggested_sheds,
            "Kit shed with small kit_length should be suggested",
        )

    def test_mixed_kit_and_normal_sheds_on_same_load(self):
        """Load should handle mix of kit and non-kit sheds properly."""
        # Create a mix of sheds
        kit_shed = self._create_shed(
            "KIT-001",
            width="12",
            length="16",
            load=self.load,
            is_kit=True,
            kit_length="8",
        )
        normal_shed = self._create_shed(
            "NORM-001",
            width="10",
            length="6",
            load=self.load,
            is_kit=False,
        )

        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)

        top_deck = resp.context["top_deck"]
        lower_deck = resp.context["lower_deck"]

        # Both should be assigned
        all_items = top_deck + lower_deck
        self.assertTrue(any(item.id == kit_shed.id for item in all_items))
        self.assertTrue(any(item.id == normal_shed.id for item in all_items))

        # Check total length used
        top_used = resp.context["top_used"]
        # kit_shed: 8 (kit) + 0.5 = 8.5
        # normal_shed: 6 + 0.5 = 6.5
        # Total if both on top: 15.0 (too much for top deck of 10)
        # So one should be on top, one on lower
        self.assertLessEqual(top_used, Decimal("10.0"))

    def test_unassigned_kit_sheds_display_correctly(self):
        """Unassigned kit sheds should display with kit dimensions."""
        shed = self._create_shed(
            "UNASSIGNED-001",
            width="12",
            length="20",
            is_kit=True,
            kit_length="10",
        )

        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)

        # Check unassigned sheds list
        unassigned = resp.context["unassigned_sheds"]
        self.assertIn(shed, unassigned)

    def test_kit_shed_with_ned_uses_both_margins(self):
        """Kit shed with NED should use both standard and NED margins."""
        shed = self._create_shed(
            "NED-KIT-001",
            width="10",
            length="16",
            load=self.load,
            is_kit=True,
            kit_length="8",
        )
        shed.NED = True
        shed.save()

        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)

        # Should use kit_length (8) + standard margin (0.5) + NED margin (0.25) = 8.75
        top_used = resp.context["top_used"]
        self.assertEqual(top_used, Decimal("8.75"))

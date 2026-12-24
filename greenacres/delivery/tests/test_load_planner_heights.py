from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase
from delivery.services.shed_heights import DEFAULT_HEIGHT_SETTINGS, get_height_alert
from delivery.services.load_planner import get_suggestions
from delivery.services.load_visualization import build_load_visualization
from delivery.validators import get_shed_ground_height, get_shed_planning_height
from inventory.models import Shed, ShedHeightProfile, ShedOption


class LoadPlannerHeightSuggestionsTests(TestCase):
    def _create_shed(self, serial: str, *, width: str = "10") -> Shed:
        return Shed.objects.create(
            serial=serial,
            width=width,
            length="8",
            style="M",
            siding_painted=True,
            siding_color="Black",
            trim_color="Black",
            roofing_color="DBla",
            status="ordd",
        )

    def test_visualization_shows_shed_serial_style_and_size(self):
        shed = self._create_shed("HEIGHT-VIZ-001", width="10")

        result = build_load_visualization([shed], [], [])

        box = result["decks"][0]["boxes"][0]
        self.assertEqual(box["label"], "HEIGHT-VIZ-001")
        self.assertEqual(box["shed_style"], "Monterey")
        self.assertEqual(box["shed_size"], "10 x 8 ft")

    def test_visualization_uses_kit_dimensions_for_shed_label(self):
        shed = self._create_shed("HEIGHT-VIZ-002", width="12")
        shed.kit_width = "8"
        shed.kit_length = "10"
        shed.save(update_fields=["kit_width", "kit_length"])
        kit_option = ShedOption.objects.create(name="Kit", code="SOBOS")
        shed.options.add(kit_option)

        result = build_load_visualization([shed], [], [])

        box = result["decks"][0]["boxes"][0]
        self.assertEqual(box["shed_size"], "8 x 10 ft")

    def test_suggestions_account_for_wall_raise_assignment_note(self):
        # A width's own height would win over the all-widths default set here.
        ShedHeightProfile.objects.exclude(width=None).delete()
        ShedHeightProfile.objects.update_or_create(
            style="M",
            width=None,
            defaults={"base_height_ft": Decimal("13.50")},
        )
        wall_raise = ShedOption.objects.create(name="Wall Raise", code="SORW")
        shed = self._create_shed("HEIGHT-001")
        shed.option_links.create(option=wall_raise, quantity=1, note='12" wall raise')

        suggestions = get_suggestions(
            Shed.objects.filter(pk=shed.pk).prefetch_related("options", "option_links__option"),
            Decimal("0"),
            Decimal("0"),
        )

        self.assertNotIn(shed, suggestions)

    def test_suggestions_account_for_wall_raise_assignment_without_inches(self):
        # A width's own height would win over the all-widths default set here.
        ShedHeightProfile.objects.exclude(width=None).delete()
        ShedHeightProfile.objects.update_or_create(
            style="M",
            width=None,
            defaults={"base_height_ft": Decimal("13.20")},
        )
        wall_raise = ShedOption.objects.create(name="Wall Raise", code="SORW")
        shed = self._create_shed("HEIGHT-002")
        shed.option_links.create(option=wall_raise, quantity=1, note="")

        suggestions = get_suggestions(
            Shed.objects.filter(pk=shed.pk).prefetch_related("options", "option_links__option"),
            Decimal("0"),
            Decimal("0"),
        )

        self.assertNotIn(shed, suggestions)

    def test_width_specific_height_profile_is_used_over_style_default(self):
        # A width's own height would win over the all-widths default set here.
        ShedHeightProfile.objects.exclude(width=None).delete()
        ShedHeightProfile.objects.update_or_create(
            style="M",
            width=None,
            defaults={"base_height_ft": Decimal("10.00")},
        )
        ShedHeightProfile.objects.update_or_create(
            style="M",
            width="8",
            defaults={"base_height_ft": Decimal("14.10")},
        )
        shed = self._create_shed("HEIGHT-003", width="8")

        suggestions = get_suggestions(
            Shed.objects.filter(pk=shed.pk).prefetch_related("options", "option_links__option"),
            Decimal("0"),
            Decimal("0"),
        )

        self.assertNotIn(shed, suggestions)

    def test_style_default_height_profile_used_when_width_profile_missing(self):
        # A width's own height would win over the all-widths default set here.
        ShedHeightProfile.objects.exclude(width=None).delete()
        ShedHeightProfile.objects.update_or_create(
            style="M",
            width=None,
            defaults={"base_height_ft": Decimal("14.10")},
        )
        shed = self._create_shed("HEIGHT-004", width="12")

        suggestions = get_suggestions(
            Shed.objects.filter(pk=shed.pk).prefetch_related("options", "option_links__option"),
            Decimal("0"),
            Decimal("0"),
        )

        self.assertNotIn(shed, suggestions)

    def test_13ft_6in_base_height_with_cupola_hits_max_height_boundary(self):
        # A width's own height would win over the all-widths default set here.
        ShedHeightProfile.objects.exclude(width=None).delete()
        ShedHeightProfile.objects.update_or_create(
            style="M",
            width=None,
            defaults={"base_height_ft": Decimal("13.60")},
        )
        cupola = ShedOption.objects.create(name="Cupola", code="CUP")
        shed = self._create_shed("HEIGHT-005", width="12")
        shed.option_links.create(option=cupola, quantity=1, note="")

        suggestions = get_suggestions(
            Shed.objects.filter(pk=shed.pk).prefetch_related("options", "option_links__option"),
            Decimal("0"),
            Decimal("0"),
        )

        self.assertIn(shed, suggestions)

    def test_planning_height_combines_configured_options_and_metal_roof(self):
        shed = self._create_shed("HEIGHT-006")
        shed.roofing_color = "Metal"
        shed.save(update_fields=["roofing_color"])
        ridge_vent = ShedOption.objects.create(name="Ridge Vent", code="VENT")
        cupola = ShedOption.objects.create(name="Cupola", code="CUP")
        wall_raise = ShedOption.objects.create(name="Wall Raise", code="WALL")
        shed.option_links.create(option=ridge_vent, quantity=1)
        shed.option_links.create(option=cupola, quantity=1)
        shed.option_links.create(
            option=wall_raise, quantity=1, note='18" wall raise'
        )

        settings = {
            **DEFAULT_HEIGHT_SETTINGS,
            "ridge_vent_add_inches": 4,
            "cupola_add_inches": 7,
            "metal_roof_add_inches": 2,
        }
        height = get_shed_planning_height(
            shed,
            height_settings=settings,
            base_heights={("M", "10"): Decimal("10.00")},
        )

        self.assertEqual(height, Decimal("10") + Decimal(31) / Decimal(12))

    def test_shed_specific_height_override_replaces_calculated_height(self):
        shed = self._create_shed("HEIGHT-007")
        shed.overall_height_override_inches = 151
        shed.save(update_fields=["overall_height_override_inches"])

        height = get_shed_planning_height(
            shed,
            height_settings=DEFAULT_HEIGHT_SETTINGS,
            base_heights={("M", "10"): Decimal("10.00")},
        )

        self.assertEqual(height, Decimal(151) / Decimal(12))

    def test_ground_height_includes_actual_assigned_deck_clearance(self):
        shed = self._create_shed("HEIGHT-008")
        settings = {
            **DEFAULT_HEIGHT_SETTINGS,
            "top_deck_height_inches": 54,
            "lower_deck_height_inches": 34,
        }
        base_heights = {("M", "10"): Decimal("10.00")}

        top_height = get_shed_ground_height(
            shed, "top", height_settings=settings, base_heights=base_heights
        )
        lower_height = get_shed_ground_height(
            shed, "lower", height_settings=settings, base_heights=base_heights
        )
        unassigned_height = get_shed_ground_height(
            shed, None, height_settings=settings, base_heights=base_heights
        )

        self.assertEqual(top_height, Decimal("14.5"))
        self.assertEqual(lower_height, Decimal("10") + Decimal(34) / Decimal(12))
        self.assertIsNone(unassigned_height)

    def test_visualization_reports_only_tallest_assigned_shed_from_ground(self):
        top_shed = self._create_shed("HEIGHT-009", width="10")
        lower_shed = self._create_shed("HEIGHT-010", width="12")
        unassigned_shed = self._create_shed("HEIGHT-011", width="8")
        settings = {
            **DEFAULT_HEIGHT_SETTINGS,
            "top_deck_height_inches": 54,
            "lower_deck_height_inches": 34,
        }
        base_heights = {
            ("M", "10"): Decimal("10.00"),
            ("M", "12"): Decimal("11.00"),
            ("M", "8"): Decimal("18.00"),
        }

        with (
            patch("delivery.services.load_visualization.get_height_settings", return_value=settings),
            patch("delivery.services.load_planner._build_base_height_map", return_value=base_heights),
        ):
            result = build_load_visualization(
                [top_shed], [lower_shed], [unassigned_shed]
            )

        self.assertEqual(result["ground_height_inches"], 174)
        self.assertEqual(result["ground_height_shed"]["item_label"], top_shed.serial)
        self.assertEqual(len(result["height_alerts"]), 1)
        self.assertEqual(result["height_alerts"][0]["height_inches"], 174)
        self.assertNotIn(unassigned_shed.serial, result["ground_height_shed"]["item_label"])

    def test_height_alert_uses_highest_reached_threshold_and_message(self):
        settings = {
            **DEFAULT_HEIGHT_SETTINGS,
            "caution_message": "Check clearance.",
            "warning_message": "Verify route.",
            "danger_message": "Stop and escalate.",
        }

        alert = get_height_alert(168, settings)

        self.assertEqual(alert["key"], "danger")
        self.assertEqual(alert["label"], "Danger")
        self.assertEqual(alert["message"], "Stop and escalate.")
        self.assertIsNone(get_height_alert(143, settings))


    def test_a_kit_is_planned_at_five_feet_everywhere(self):
        kit = self._create_shed("HEIGHT-KIT", width="12")
        kit.options.add(ShedOption.objects.create(name="Kit", code="SOBOS"))
        kit.options.add(ShedOption.objects.create(name="Ridge Vent", code="RV-KIT"))
        self.assertEqual(get_shed_planning_height(kit), 5)
        plan = build_load_visualization([], [kit], [], item_configs={})
        self.assertEqual(plan["decks"][1]["boxes"][0]["shed_height_inches"], 60)
        self.assertEqual(plan["highest_point"]["height_inches"], 94)
        self.assertEqual(plan["height_alerts"], [])

        # The finished shed would be too tall to suggest. The kit is not.
        ShedHeightProfile.objects.filter(style="M").delete()
        ShedHeightProfile.objects.create(style="M", width=None, base_height_ft="15.00")
        shed = self._create_shed("HEIGHT-BUILT", width="12")
        self.assertEqual(get_suggestions([shed, kit], 0, 0), [kit])

        kit.overall_height_override_inches = 66
        self.assertEqual(get_shed_planning_height(kit), 5.5)

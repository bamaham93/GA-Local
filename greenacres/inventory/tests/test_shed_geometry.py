"""Shared shed geometry (issue #684, Phase 1)."""

import json
import math
from io import StringIO

from delivery.management.commands.compare_shed_geometry import comparison_row
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from inventory.buildsheet_floorplan import wall_point
from inventory.designer_layout import to_legacy
from inventory.models import (
    FloorplanPlacement,
    Shed,
    ShedOption,
    ShedOptionAssignment,
)
from inventory.shed_geometry import (
    PROFILES,
    WALLS,
    geometry_for_shed,
    geometry_from_config,
    loading_direction,
    plan_to_trailer,
    wall_heights,
    wall_to_plan,
)
from inventory.shed_height_reference import CATALOG_PEAKS


def design(style="a-frame", width=10, length=16, **extra):
    walls = {wall: [] for wall in WALLS}
    walls.update(extra.pop("walls", {}))
    return {"style": style, "width": width, "length": length, "walls": walls, **extra}


class GeometryFromDesignTests(SimpleTestCase):
    def test_every_offered_style_has_a_complete_exterior(self):
        for style in PROFILES:
            geometry = geometry_from_config(design(style, 12, 20, roof="metal"))
            with self.subTest(style=style):
                self.assertEqual(geometry.missing, [])
                self.assertGreater(geometry.bounds["height"].value, 6)
                self.assertGreater(geometry.bounds["length"].value, 20)
                self.assertGreater(geometry.bounds["width"].value, 12)
                json.dumps(geometry.as_dict(), allow_nan=False)

    def test_a_frame_peak(self):
        roof = geometry_from_config(design()).roof
        # 6'6" wall + 8 5/8" floor + 5 ft of run at 5/12, plus the roof deck.
        expected = 6.5 + 8.625 / 12 + 5 * 5 / 12 + 0.22 * math.hypot(1, 5 / 12)
        self.assertEqual(roof["ridges"][0]["z"], 0)
        self.assertAlmostEqual(roof["ridges"][0]["height"], expected)

    def test_uneven_walls_and_eaves(self):
        quaker = geometry_from_config(design("quaker"))
        self.assertEqual(quaker.walls["front"].value, 7)
        self.assertEqual(quaker.walls["back"].value, 6)
        self.assertEqual(quaker.roof["overhang"]["front"], 1.25)
        self.assertLess(quaker.roof["overhang"]["back"], 0.5)
        self.assertGreater(quaker.roof["ridges"][0]["z"], 0)
        # The studio is a single slope that rises 3 in 12 toward the front.
        studio = wall_heights("studio", 12, settings={})
        self.assertEqual(studio, (9, 6))

    def test_wall_raise_and_garage_minimum(self):
        self.assertEqual(
            wall_heights("a-frame", 12, wall_raise_inches=12, settings={}), (7.5, 7.5)
        )
        self.assertEqual(
            wall_heights("a-frame", 12, has_garage=True, settings={}),
            (88 / 12, 88 / 12),
        )
        self.assertEqual(
            wall_heights("a-frame", 12, settings={"wallDefault": 7}), (7, 7)
        )

    def test_garage_walls_differ_from_sheds_of_the_same_style(self):
        for style, inches in (
            ("a-frame-garage", 88),
            ("cape-cod-garage", 88),
            ("dutch-barn-garage", 88),
            ("double-wide-garage", 88),
            ("classic-garage", 76),
            ("classic", 78),
        ):
            for has_garage in (False, True):
                if style == "classic" and has_garage:
                    continue
                walls = wall_heights(style, 12, has_garage=has_garage, settings={})
                with self.subTest(style=style, has_garage=has_garage):
                    self.assertAlmostEqual(walls[0] * 12, inches)
                    self.assertAlmostEqual(walls[1] * 12, inches)

    def test_cupola_is_drawn_but_left_out_of_shipping_height(self):
        plain = geometry_from_config(design()).bounds["height"].value
        cupola = geometry_from_config(design(vents={"cupola": "medium"}))
        self.assertEqual(cupola.bounds["height"].value, plain)
        self.assertGreater(cupola.protrusions[0]["top"], plain + 2)
        vent = geometry_from_config(design(vents={"ridge": True}))
        self.assertGreater(vent.bounds["height"].value, plain)

    def test_barn_roofs_match_the_catalog_peaks(self):
        for style, code in (("dutch-barn", "DBarn"), ("mini-barn", "MBarn")):
            for width, inches in CATALOG_PEAKS[code].items():
                drawn = geometry_from_config(design(style, int(width), 16))
                with self.subTest(style=style, width=width):
                    self.assertAlmostEqual(
                        drawn.bounds["height"].value * 12, inches, delta=0.5
                    )

    def test_unknown_values_stay_unknown(self):
        geometry = geometry_from_config(design(style=None))
        self.assertIsNone(geometry.roof)
        self.assertEqual(geometry.bounds, {})
        self.assertTrue(geometry.missing)
        self.assertIsNone(geometry_from_config({"length": 0}).length.value)
        dormer = geometry_from_config(design("classic", dormer="country"))
        self.assertIn("dormer dimensions", dormer.missing)
        self.assertIsNone(dormer.protrusions[0]["top"])
        door = geometry_from_config(
            design(walls={"front": [{"type": "double5", "x": 0}]})
        ).openings[0]
        self.assertEqual((door["width"], door["swing"]), (5, "unknown"))

    def test_same_input_gives_same_output(self):
        config = design("classic", vents={"ridge": True})
        self.assertEqual(
            geometry_from_config(config).as_dict(),
            geometry_from_config(config).as_dict(),
        )

    def test_wall_positions_agree_with_the_printed_floorplan(self):
        for wall, offset in (("front", 5), ("back", 5), ("left", 3), ("right", 3)):
            x, z = wall_to_plan(wall, offset, 16, 10)
            self.assertEqual((x + 8, 5 - z), wall_point(wall, offset, 16, 10))

    def test_trailer_position_needs_a_stated_direction(self):
        # A point at the left gable, on the front wall.
        self.assertEqual(
            plan_to_trailer(-8, 5, length=16, front_of_shed="left", start=10), (10, -5)
        )
        self.assertEqual(
            plan_to_trailer(-8, 5, length=16, front_of_shed="right", start=10), (26, 5)
        )
        with self.assertRaises(ValueError):
            plan_to_trailer(0, 0, length=16, front_of_shed=None)


class LoadingDirectionTests(SimpleTestCase):
    """Garage door rear, dormer right, side door right, gable door rear, in that order."""

    def direction(self, dormer=None, **walls):
        walls = {
            wall: [{"type": kind, "x": 0} for kind in kinds.split()]
            for wall, kinds in walls.items()
        }
        return geometry_from_config(design(walls=walls, dormer=dormer)).loading

    def test_each_rule_alone(self):
        for expected, rule, kwargs in (
            ("left", "garage door to the rear", {"left": "garage"}),
            ("right", "garage door to the rear", {"right": "garage"}),
            ("left", "dormer to the right", {"dormer": "transom"}),
            ("left", "side door to the right", {"front": "single"}),
            ("right", "side door to the right", {"back": "double5"}),
            ("left", "gable door to the rear", {"left": "single"}),
            ("right", "gable door to the rear", {"right": "double6"}),
        ):
            with self.subTest(**kwargs):
                result = self.direction(**kwargs)
                self.assertEqual((result["rear"], result["rule"]), (expected, rule))
                self.assertNotEqual(result["front_of_shed"], expected)
                self.assertEqual(result["unmet"], [])

    def test_the_first_rule_wins_and_the_rest_are_reported(self):
        result = self.direction(right="garage", dormer="country", front="single")
        self.assertEqual(result["rear"], "right")
        self.assertEqual(
            result["unmet"], ["dormer to the right", "side door to the right"]
        )
        result = self.direction(dormer="country", back="single")
        self.assertEqual(result["rule"], "dormer to the right")
        self.assertEqual(result["unmet"], ["side door to the right"])
        result = self.direction(front="single", right="double5")
        self.assertEqual(result["rule"], "side door to the right")
        self.assertEqual(result["unmet"], ["gable door to the rear"])

    def test_a_door_the_rule_puts_on_the_right_lands_on_the_right(self):
        for wall in ("front", "back"):
            result = self.direction(**{wall: "single"})
            x, z = wall_to_plan(wall, 0, 16, 10)
            _, across = plan_to_trailer(
                x, z, length=16, front_of_shed=result["front_of_shed"]
            )
            self.assertEqual(across, 5)
        result = self.direction(right="garage")
        behind, _ = plan_to_trailer(
            *wall_to_plan("right", 0, 16, 10),
            length=16,
            front_of_shed=result["front_of_shed"],
        )
        self.assertEqual(behind, 16)

    def test_a_tie_moves_on_to_the_next_rule(self):
        result = self.direction(front="single", back="single", right="single")
        self.assertEqual(result["rule"], "gable door to the rear")
        self.assertIsNone(self.direction(left="single", right="single")["rear"])
        self.assertIsNone(self.direction(front="win18x27")["rear"])

    def test_an_unplaced_door_is_not_guessed(self):
        garage, door = {"kind": "garage"}, {"kind": "door"}
        placed = [{"kind": "door", "wall": "front"}]
        self.assertIsNone(loading_direction(placed, [garage], dormer="transom")["rear"])
        self.assertIsNone(loading_direction([], [door])["rear"])
        self.assertEqual(
            loading_direction([], [door], dormer="transom")["rear"], "left"
        )


class GeometryForInventoryTests(TestCase):
    def setUp(self):
        self.shed = Shed.objects.create(
            serial="GEO-1",
            width="10",
            length="16",
            style="AFram",
            status="toord",
            roofing_color="CGray",
        )

    def option(self, code, name, quantity=1):
        option, _ = ShedOption.objects.get_or_create(code=code, defaults={"name": name})
        return ShedOptionAssignment.objects.create(
            shed=self.shed, option=option, quantity=quantity
        )

    def test_saved_and_unplaced_openings(self):
        windows = self.option("SOW1827", "18x27 Window", 2)
        FloorplanPlacement.objects.create(
            shed=self.shed,
            option_assignment=windows,
            placement_index=1,
            placed_by=get_user_model().objects.create_user("placer"),
            **to_legacy("front", 5, 10, 16),
        )
        geometry = geometry_for_shed(self.shed)
        self.assertEqual(
            [(o["wall"], o["offset"]) for o in geometry.openings], [("front", 5)]
        )
        self.assertEqual([o["index"] for o in geometry.unplaced], [2])

    def test_options_change_the_height_and_an_entered_height_wins(self):
        plain = geometry_for_shed(self.shed).bounds["height"]
        self.option("SORW12", "12 Inch Wall Raise")
        raised = geometry_for_shed(self.shed).bounds["height"]
        self.assertAlmostEqual(raised.value - plain.value, 1)
        self.assertEqual(raised.basis, "estimate")
        self.shed.overall_height_override_inches = 130
        measured = geometry_for_shed(self.shed).bounds["height"]
        self.assertEqual(
            (measured.basis, round(measured.value * 12)), ("measured", 130)
        )

    def test_kit_is_not_given_a_height(self):
        self.option("SOBOS", "Build On Site")
        self.shed.kit_length = "12"
        self.shed.save()
        geometry = geometry_for_shed(self.shed)
        self.assertEqual(geometry.kit["length"], 12)
        self.assertIsNone(geometry.kit["height"])
        self.assertIn("packed kit height", geometry.missing)

    def test_custom_roof_color_leaves_the_material_open(self):
        self.shed.roofing_color = "custom"
        self.assertIn("roof material", geometry_for_shed(self.shed).missing)

    def test_comparison_reports_without_changing_anything(self):
        before = Shed.objects.filter(pk=self.shed.pk).values().get()
        out = StringIO()
        call_command("compare_shed_geometry", stdout=out, stderr=StringIO())
        self.assertIn("GEO-1,A-Frame,10x16,", out.getvalue())
        self.assertEqual(before, Shed.objects.filter(pk=self.shed.pk).values().get())
        row = comparison_row(self.shed)
        self.assertAlmostEqual(
            row["difference_in"],
            row["geometry_height_in"] - row["planner_height_in"],
            delta=0.11,
        )

from types import SimpleNamespace

from django.test import SimpleTestCase, TestCase

from delivery.services.load_visualization import build_load_visualization
from inventory.models import Shed, ShedOption


class ShedLabelVisualizationTests(TestCase):
    def _create_shed(self, **overrides):
        values = {
            "serial": "GA-1001",
            "width": "10",
            "length": "12",
            "style": Shed.Style.CAPE_COD,
            "siding_painted": True,
            "siding_color": "Black",
            "trim_color": "Black",
            "roofing_color": "DBla",
            "status": Shed.Status.ORDERED,
        }
        values.update(overrides)
        return Shed.objects.create(**values)

    def test_shed_visualization_includes_serial_style_and_size(self):
        shed = self._create_shed()

        result = build_load_visualization([shed], [], [])

        box = result["decks"][0]["boxes"][0]
        self.assertEqual(box["label"], "GA-1001")
        self.assertEqual(box["shed_style"], "Cape Cod")
        self.assertEqual(box["shed_size"], "10 x 12 ft")

    def test_kit_shed_visualization_uses_kit_size(self):
        shed = self._create_shed(width="12")
        shed.kit_width = "8"
        shed.kit_length = "10"
        shed.save(update_fields=["kit_width", "kit_length"])
        kit_option = ShedOption.objects.create(name="Kit", code="SOBOS")
        shed.options.add(kit_option)

        result = build_load_visualization([shed], [], [])

        box = result["decks"][0]["boxes"][0]
        self.assertEqual(box["shed_size"], "8 x 10 ft")

    def _plan_reported_load(self, **clamps):
        """The load whose roofs were drawn touching, with no gap at the eaves."""
        sheds = [
            self._create_shed(serial=serial, style=style, width=width, length=length, NED=ned)
            for serial, style, width, length, ned in (
                ("LS264173", Shed.Style.MONTEREY, "8", "8", True),
                ("LS264175", Shed.Style.A_FRAME, "8", "10", False),
                ("LS264174", Shed.Style.QUAKER, "10", "10", False),
            )
        ]
        configs = {f"shed_{shed.pk}": clamps for shed in sheds} if clamps else {}
        return build_load_visualization([], sheds, [], configs)["decks"][1]

    def assert_gap_at_every_roof_edge(self, deck, clamp):
        """Six inches clear from roof edge to roof edge, on top of any clamps."""
        end = 0
        for box in deck["boxes"]:
            front = box["x"] * 12 - box["front_eaves_inches"]
            self.assertAlmostEqual(front - end, 6 + clamp, msg=box["label"])
            end = box["x"] * 12 + box["length"] * 12 + box["rear_eaves_inches"]
        self.assertAlmostEqual(end, deck["used"] * 12)

    def test_six_inches_are_kept_between_roof_edges_at_any_trim_level(self):
        deck = self._plan_reported_load()
        self.assertEqual([box["eaves_inches"] for box in deck["boxes"]], [14, 12, 12])
        self.assert_gap_at_every_roof_edge(deck, clamp=0)
        self.assertEqual(deck["remaining_inches"], 124)

    def test_clamps_get_their_own_room_ahead_of_the_shed(self):
        deck = self._plan_reported_load(clamps_required=True)
        self.assert_gap_at_every_roof_edge(deck, clamp=6)
        self.assertEqual(deck["remaining_inches"], 124 - 18)

    def test_a_signature_hip_roof_has_eaves_all_around(self):
        shed = self._create_shed(style=Shed.Style.PROVINCIAL)
        deck = build_load_visualization([shed], [], [], {})["decks"][0]
        self.assertEqual(deck["boxes"][0]["eaves_inches"], 14)

    def test_clamps_push_the_last_shed_past_the_trailer(self):
        shed = self._create_shed(length="42")
        configs = {"_defaults": {"signature_eaves_per_side_inches": 1}}
        fits = build_load_visualization([], [shed], [], configs)
        self.assertEqual(fits["overhang_alerts"], [])
        over = build_load_visualization(
            [], [shed], [], {**configs, f"shed_{shed.pk}": {"clamps_required": True}}
        )
        self.assertEqual(over["overhang_alerts"][0]["overhang_inches"], 2)


class LoadVisualizationTests(SimpleTestCase):
    def test_order_and_overhang_are_visible_without_moving_items(self):
        first = SimpleNamespace(serial="A", length="8", width="12")
        second = SimpleNamespace(serial="B", length="4", width="10")
        result = build_load_visualization([first, second], [], [])
        boxes = result["decks"][0]["boxes"]
        self.assertEqual([box["x"] for box in boxes], [0, 8.0])
        self.assertFalse(boxes[0]["beyond_deck"])
        self.assertTrue(boxes[1]["beyond_deck"])
        self.assertEqual(result["decks"][0]["used"], 12.0)

    def test_lower_deck_has_six_inch_front_clearance_without_top_overhang(self):
        lower = SimpleNamespace(serial="LOWER", length="12", width="10")

        result = build_load_visualization([], [lower], [])
        deck = result["decks"][1]
        box = deck["boxes"][0]

        self.assertEqual(box["x"], 0.5)
        self.assertEqual(box["front_clearance_inches"], 6)
        self.assertEqual(deck["leading_clearance_inches"], 6)
        self.assertEqual(deck["used"], 12.5)

    def test_lower_deck_sheds_shift_past_top_overhang_with_clearance(self):
        top = SimpleNamespace(serial="TOP", length="12", width="10")
        lower = SimpleNamespace(serial="LOWER", length="12", width="10")

        result = build_load_visualization([top], [lower], [])
        lower_deck = result["decks"][1]
        box = lower_deck["boxes"][0]

        self.assertEqual(box["x"], 2.5)
        self.assertEqual(box["front_clearance_inches"], 6)
        self.assertEqual(box["top_deck_overhang_inches"], 24)
        self.assertEqual(lower_deck["leading_clearance_inches"], 30)
        self.assertEqual(lower_deck["top_deck_overhang_inches"], 24)
        self.assertEqual(lower_deck["used"], 14.5)

    def test_ned_eaves_are_split_between_shed_front_and_rear(self):
        shed = SimpleNamespace(
            pk=1, serial="NED", length="8", width="10", NED=True
        )

        result = build_load_visualization(
            [shed], [], [], {"_defaults": {"ned_eaves_per_side_inches": 7}}
        )
        box = result["decks"][0]["boxes"][0]

        self.assertEqual(box["front_eaves_inches"], 7)
        self.assertEqual(box["rear_eaves_inches"], 7)
        self.assertEqual(box["x"], 7 / 12)
        self.assertAlmostEqual(box["loaded_length"], 8 + 14 / 12)

    def test_kit_dimensions_and_unplaced_items(self):
        kit = SimpleNamespace(
            serial="KIT", length="12", width="10",
            kit_length="6", kit_width="4", kit=True
        )
        unknown = SimpleNamespace(pk=3, serial="OTHER", length="", width="")
        result = build_load_visualization(
            [kit, unknown], [], [SimpleNamespace(serial="LATER")]
        )
        self.assertEqual(result["decks"][0]["boxes"][0]["length"], 6.0)
        self.assertEqual(result["decks"][0]["boxes"][0]["width"], 4.0)
        self.assertEqual(result["unplaced"], ["OTHER (length unavailable)", "LATER"])

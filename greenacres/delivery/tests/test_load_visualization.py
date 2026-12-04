from types import SimpleNamespace

from django.test import SimpleTestCase
from delivery.services.load_visualization import build_load_visualization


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

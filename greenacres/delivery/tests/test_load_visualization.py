from django.test import TestCase

from delivery.services.load_visualization import build_load_visualization
from inventory.models import Shed, ShedOption


class LoadVisualizationTests(TestCase):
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

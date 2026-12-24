from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase
from inventory.buildsheet_floorplan import (
    OPENING_WIDTHS,
    draw_floorplan,
    floorplan_geometry,
)
from inventory.buildsheet_native import draw_native_page, validate_native
from inventory.designer_layout import to_legacy
from pypdf import PdfReader
from reportlab.pdfgen.canvas import Canvas


class BuildsheetFloorplanTests(SimpleTestCase):
    def test_floorplan_element_preserves_bounds(self):
        element = {"type": "floorplan", "x": 30, "y": 40, "w": 250, "h": 140}
        with patch("inventory.buildsheet_native.rule_fields", return_value=[]):
            with patch(
                "inventory.buildsheet_native.ShedOption.objects.filter"
            ) as query:
                query.return_value.values_list.return_value = []
                data = validate_native({"format": "native-v1", "elements": [element]})
                self.assertEqual(data["elements"], [element])
                with self.assertRaises(ValueError):
                    validate_native(
                        {"format": "native-v1", "elements": [{**element, "w": 700}]}
                    )
        buffer = BytesIO()
        pdf = Canvas(buffer, pagesize=(612, 792))
        with patch("inventory.buildsheet_native.draw_floorplan") as draw:
            draw_native_page(pdf, data)
            draw.assert_called_once_with(pdf, (30, 612, 250, 140), None)

    def test_saved_placement_uses_designer_orientation_and_opening_width(self):
        option = SimpleNamespace(
            name="5' Painted Door",
            code="SPODD5",
            floorplan_width_ft=None,
            floorplan_depth_ft=None,
        )
        placement = SimpleNamespace(
            pos_x=0,
            pos_y=8,
            wall="left",
            option_assignment=SimpleNamespace(option=option),
        )
        manager = SimpleNamespace(
            select_related=lambda *args: SimpleNamespace(all=lambda: [placement])
        )
        shed = SimpleNamespace(width="10", length="16", floorplan_placements=manager)
        length, width, features = floorplan_geometry(shed)
        self.assertEqual((length, width), (16, 10))
        self.assertEqual(features[0][:6], ("front", 8, 0, 5, 0.5, "door"))
        buffer = BytesIO()
        pdf = Canvas(buffer, pagesize=(612, 792))
        draw_floorplan(pdf, (50, 400, 300, 200), shed)
        pdf.save()
        reader = PdfReader(buffer)
        self.assertEqual(len(reader.pages), 1)
        self.assertIn(b" re W* n", reader.pages[0].get_contents().get_data())

    def test_every_designer_opening_has_its_width(self):
        # 18 x 36 windows were missing and drew 3 ft wide.
        self.assertEqual(OPENING_WIDTHS["win18x36"], 1.5)
        self.assertEqual(OPENING_WIDTHS["garage"], 9)

    def test_off_center_features_are_not_mirrored(self):
        """A centered feature cannot show which way a wall runs."""
        option = SimpleNamespace(
            name="18x27 window",
            code="SOW1827",
            floorplan_width_ft=None,
            floorplan_depth_ft=None,
        )
        # Designer wall and offset -> feet from the left gable, feet from the front.
        # The browser test checks the same numbers against the Designer's plan view.
        for wall, offset, expected in (
            ("front", 5, (13, 0)),
            ("back", 5, (3, 10)),
            ("left", 3, (0, 2)),
            ("right", 3, (16, 8)),
        ):
            placement = SimpleNamespace(
                option_assignment=SimpleNamespace(option=option),
                **to_legacy(wall, offset, 10, 16),
            )
            manager = SimpleNamespace(
                select_related=lambda *args, p=placement: SimpleNamespace(
                    all=lambda: [p]
                )
            )
            shed = SimpleNamespace(
                width="10", length="16", floorplan_placements=manager
            )
            feature = floorplan_geometry(shed)[2][0]
            with self.subTest(wall=wall):
                self.assertEqual((feature[0], feature[1:3]), (wall, expected))

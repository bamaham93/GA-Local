# file: inventory/tests/test_buildsheet_generation.py
"""
Tests for buildsheet PDF generation, ensuring the image file path is resolved correctly.
"""
import os
import shutil
import tempfile
from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from django.urls import reverse
from pypdf import PdfReader
from reportlab.pdfgen import canvas

from inventory.buildsheet_tool import Buildsheet
from inventory.models import Shed, ShedOption, ShedOptionAssignment

User = get_user_model()


def _pdf_bytes(label="UPLOADED TEMPLATE"):
    buffer = BytesIO()
    c = canvas.Canvas(buffer, pagesize=(612, 792))
    c.drawString(72, 720, label)
    c.save()
    return buffer.getvalue()


class BuildsheetGenerationTests(TestCase):
    """
    Test buildsheet PDF generation to ensure no OSError due to incorrect file paths.
    """

    def setUp(self):
        """Create a basic shed for testing buildsheet generation."""
        self.shed = Shed.objects.create(
            serial="LS000100",
            width="10",
            length="16",
            style="M",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status="inv",
        )

    def test_buildsheet_image_path_is_absolute(self):
        """Verify that the buildsheet uses an absolute path for the image file."""
        buildsheet = Buildsheet(self.shed)
        
        # The path should be absolute
        self.assertTrue(
            os.path.isabs(buildsheet.image_path),
            f"Image path should be absolute, got: {buildsheet.image_path}",
        )
        
        # The path should exist
        self.assertTrue(
            os.path.exists(buildsheet.image_path),
            f"Image file does not exist at: {buildsheet.image_path}",
        )

    def test_buildsheet_generate_succeeds(self):
        """Verify that buildsheet.generate() completes without raising OSError."""
        buildsheet = Buildsheet(self.shed)
        
        # This should not raise an OSError
        pdf_buffer = buildsheet.generate()
        
        # Verify we got a PDF buffer with content
        # The buffer position will be at 0 because seek(0) is called at the end of generate()
        self.assertIsNotNone(pdf_buffer)
        # Check if buffer has content by reading it
        content = pdf_buffer.read()
        self.assertGreater(len(content), 0, "PDF buffer should contain data")
        # Verify it's a PDF (starts with %PDF)
        self.assertTrue(content.startswith(b'%PDF'), "Generated content should be a PDF")

    def test_filled_form_view_returns_pdf(self):
        """
        Verify that the filled_form view returns a PDF response without errors.
        This is an end-to-end test of the fix.
        """
        # Create a user and login
        User.objects.create_user(username="testuser", password="testpass")
        self.client.login(username="testuser", password="testpass")
        
        # Request the filled form for the shed
        response = self.client.get(reverse("filled_form", args=[self.shed.pk]))
        
        # Should return 200 OK
        self.assertEqual(response.status_code, 200)
        
        # Should be a PDF
        self.assertEqual(response["Content-Type"], "application/pdf")
        
        # Should have content (FileResponse uses streaming_content)
        content = b"".join(response.streaming_content)
        self.assertGreater(len(content), 0)
        # Verify it's a PDF
        self.assertTrue(content.startswith(b'%PDF'), "Response should contain a PDF")

    def test_filled_form_pdf_filename_matches_serial(self):
        """
        Verify that the PDF filename matches the shed serial number.
        """
        # Create a user and login
        User.objects.create_user(username="testuser2", password="testpass")
        self.client.login(username="testuser2", password="testpass")
        
        # Request the filled form for the shed
        response = self.client.get(reverse("filled_form", args=[self.shed.pk]))
        
        # Should return 200 OK
        self.assertEqual(response.status_code, 200)
        
        # Verify filename in Content-Disposition header matches serial number
        content_disposition = response.get("Content-Disposition", "")
        expected_filename = f"{self.shed.serial}.pdf"
        self.assertIn(expected_filename, content_disposition, 
                      f"Content-Disposition should contain filename '{expected_filename}'")
        self.assertIn("inline", content_disposition,
                      "Content-Disposition should indicate inline for viewer display")

    def test_buildsheet_writes_order_and_pickup_dates(self):
        """Verify buildsheet renderer emits order and pickup dates in MM/DD/YYYY format."""
        from datetime import date
        from unittest.mock import patch

        self.shed.order_date = date(2025, 6, 10)
        self.shed.pickup_date = date(2025, 6, 15)
        self.shed.save()

        captured_strings = []

        def _record_draw_string(self_canvas, x, y, text):
            captured_strings.append(text)

        with patch("reportlab.pdfgen.canvas.Canvas.drawString", autospec=True, side_effect=_record_draw_string):
            buildsheet = Buildsheet(self.shed)
            buildsheet.generate()

        self.assertIn("06/10/2025", captured_strings)
        self.assertIn("06/15/2025", captured_strings)

    def test_buildsheet_draws_window_trim_when_set(self):
        """Buildsheet should draw window trim color only when window_trim_color is set."""
        from unittest.mock import patch

        import inventory.buildsheet_tool as bt

        self.shed.window_trim_color = "Whi"
        self.shed.save()

        original_draw_color = bt.draw_color

        with patch("inventory.buildsheet_tool.draw_color", wraps=original_draw_color) as mock_draw_color:
            buildsheet = Buildsheet(self.shed)
            buildsheet.generate()

        # Ensure draw_color was invoked specifically for the window trim color/column.
        mock_draw_color.assert_any_call(self.shed.window_trim_color, "window_trim")

    def test_buildsheet_no_window_trim_when_null(self):
        """Buildsheet should not draw window trim when window_trim_color is None."""
        from unittest.mock import patch

        # Ensure null in DB (default)
        self.shed.window_trim_color = None
        self.shed.save()

        with patch(
            "reportlab.pdfgen.canvas.Canvas.rect", autospec=True
        ) as mock_null_rect:
            buildsheet = Buildsheet(self.shed)
            buildsheet.generate()
        calls_without = mock_null_rect.call_count

        # Now set a window trim color and count again
        self.shed.window_trim_color = "Whi"
        self.shed.save()

        with patch(
            "reportlab.pdfgen.canvas.Canvas.rect", autospec=True
        ) as mock_set_rect:
            buildsheet = Buildsheet(self.shed)
            buildsheet.generate()
        calls_with = mock_set_rect.call_count

        self.assertLess(
            calls_without,
            calls_with,
            "Expected fewer rect calls when window_trim_color is None",
        )

    def test_buildsheet_draws_color_boxes_for_selected_colors(self):
        """Color selection boxes render whenever a non-Custom color is selected."""
        from unittest.mock import patch

        with patch(
            "inventory.buildsheet_tool.Buildsheet.get_color_box_element",
            autospec=True,
            wraps=Buildsheet.get_color_box_element,
        ) as mock_get_color_box_element:
            Buildsheet(self.shed).generate()
        # setUp assigns siding_color="Whi" and trim_color="Black"; both should
        # trigger color box resolution regardless of show_layout_bounds.
        self.assertGreater(mock_get_color_box_element.call_count, 0)

    def test_buildsheet_options_page_draws_options_on_visible_page(self):
        """Page 2 should draw assigned options inside the letter-sized canvas."""
        from unittest.mock import patch

        option = ShedOption.objects.create(name="Ridge Vent", code="SORV")
        ShedOptionAssignment.objects.create(
            shed=self.shed,
            option=option,
            quantity=2,
            note="Install centered",
        )

        drawn_strings = []

        def _record_draw_string(self_canvas, x, y, text):
            drawn_strings.append((x, y, text))

        with patch(
            "reportlab.pdfgen.canvas.Canvas.drawString",
            autospec=True,
            side_effect=_record_draw_string,
        ):
            Buildsheet(self.shed).generate()

        self.assertIn("Shed Options List", [text for _, _, text in drawn_strings])
        self.assertIn("SORV", [text for _, _, text in drawn_strings])
        self.assertIn("Ridge Vent", [text for _, _, text in drawn_strings])
        self.assertTrue(
            any(
                text == "Shed Options List" and 0 <= y <= Buildsheet.TARGET_HEIGHT
                for _, y, text in drawn_strings
            ),
            "Expected page 2 header to be drawn inside the visible letter page.",
        )


class BuildsheetLayoutDrivenGenerationTests(TestCase):
    """
    Tests for PDF generation when a BuildsheetLayout is provided, confirming that:
    - element positions from the layout override the class defaults
    - static box/text elements are rendered
    - the default layout is automatically used by the filled_form view
    """

    def setUp(self):
        self.shed = Shed.objects.create(
            serial="LS000200",
            width="10",
            length="16",
            style="M",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status="inv",
        )

    # ------------------------------------------------------------------
    # Buildsheet respects layout element positions
    # ------------------------------------------------------------------
    def test_buildsheet_uses_layout_element_position(self):
        from inventory.models import BuildsheetLayout

        layout = BuildsheetLayout.objects.create(
            name="Custom NED",
            layout_data={
                "NED": {"type": "circle", "x": 999, "y": 888, "w": 100, "h": 50, "text": ""},
            },
            is_default=False,
        )

        bs = Buildsheet(self.shed, layout=layout)
        # The effective element for "NED" should use the custom position
        ned = bs._effective_elements.get("NED")
        self.assertIsNotNone(ned)
        self.assertEqual(ned["x"], 999)
        self.assertEqual(ned["y"], 888)

    def test_buildsheet_without_layout_uses_class_defaults(self):
        bs = Buildsheet(self.shed, show_layout_bounds=True)
        # No layout → _effective_elements is None → class attribute used
        self.assertIsNone(bs._effective_elements)

    def test_layout_adds_new_element_to_effective_map(self):
        """A custom element not in class defaults is added to _effective_elements."""
        from inventory.models import BuildsheetLayout

        layout = BuildsheetLayout.objects.create(
            name="Extra Element",
            layout_data={
                "BrandNewElement": {"type": "circle", "x": 50, "y": 60, "w": 80, "h": 40, "text": ""},
            },
            is_default=False,
        )
        bs = Buildsheet(self.shed, layout=layout)
        self.assertIn("BrandNewElement", bs._effective_elements)
        # Class defaults should also still be present
        self.assertIn("NED", bs._effective_elements)

    def test_option_buildsheet_element_key_marks_custom_layout_element(self):
        """Admins can wire a new option to a custom buildsheet element without code."""
        from unittest.mock import patch

        from inventory.models import BuildsheetLayout

        layout = BuildsheetLayout.objects.create(
            name="Admin Option Layout",
            layout_data={
                "Admin Only Bubble": {
                    "type": "circle",
                    "x": 500,
                    "y": 600,
                    "w": 120,
                    "h": 60,
                    "text": "",
                },
            },
        )
        option = ShedOption.objects.create(
            name="Admin Only Option",
            code="SOADMIN",
            buildsheet_element_key="Admin Only Bubble",
        )
        ShedOptionAssignment.objects.create(shed=self.shed, option=option)

        with patch.object(Buildsheet, "circle_option", autospec=True) as mock_circle:
            Buildsheet(self.shed, layout=layout).generate()

        marked_elements = [call.args[2] for call in mock_circle.call_args_list]
        self.assertIn("Admin Only Bubble", marked_elements)

    def test_option_buildsheet_element_key_overrides_legacy_code_mapping(self):
        """Admin-selected buildsheet elements take precedence over legacy code mappings."""
        from unittest.mock import patch

        from inventory.models import BuildsheetLayout

        layout = BuildsheetLayout.objects.create(
            name="Override Layout",
            layout_data={
                "Admin Ridge Bubble": {
                    "type": "circle",
                    "x": 550,
                    "y": 650,
                    "w": 120,
                    "h": 60,
                    "text": "",
                },
            },
        )
        option = ShedOption.objects.create(
            name="Ridge Vent",
            code="SORV",
            buildsheet_element_key="Admin Ridge Bubble",
        )
        ShedOptionAssignment.objects.create(shed=self.shed, option=option)

        with patch.object(Buildsheet, "circle_option", autospec=True) as mock_circle:
            Buildsheet(self.shed, layout=layout).generate()

        marked_elements = [call.args[2] for call in mock_circle.call_args_list]
        self.assertIn("Admin Ridge Bubble", marked_elements)
        self.assertNotIn("Ridge Vent", marked_elements)

    def test_direct_option_selection_marks_the_selected_layout_element(self):
        """The layout stores actual Shed Option IDs instead of an intermediate key."""
        from unittest.mock import patch

        from inventory.models import BuildsheetLayout

        option = ShedOption.objects.create(name="Direct Option", code="SORV")
        ShedOptionAssignment.objects.create(shed=self.shed, option=option)
        layout = BuildsheetLayout.objects.create(
            name="Direct Option Layout",
            layout_data={
                "option_direct": {
                    "type": "circle",
                    "x": 500,
                    "y": 600,
                    "w": 120,
                    "h": 60,
                    "text": "",
                    "shed_option_ids": [option.pk],
                },
            },
        )

        with patch.object(Buildsheet, "circle_option", autospec=True) as mock_circle:
            Buildsheet(self.shed, layout=layout).generate()

        marked_elements = [call.args[2] for call in mock_circle.call_args_list]
        self.assertIn("option_direct", marked_elements)
        self.assertNotIn("Ridge Vent", marked_elements)

    def test_direct_selection_can_link_multiple_options_to_one_element(self):
        from unittest.mock import patch

        from inventory.models import BuildsheetLayout

        first = ShedOption.objects.create(name="First Direct Option")
        second = ShedOption.objects.create(name="Second Direct Option")
        ShedOptionAssignment.objects.create(shed=self.shed, option=first)
        ShedOptionAssignment.objects.create(shed=self.shed, option=second)
        layout = BuildsheetLayout.objects.create(
            name="Shared Direct Option Layout",
            layout_data={
                "shared_option_mark": {
                    "type": "circle",
                    "x": 500,
                    "y": 600,
                    "w": 120,
                    "h": 60,
                    "text": "",
                    "shed_option_ids": [first.pk, second.pk],
                },
            },
        )

        with patch.object(Buildsheet, "circle_option", autospec=True) as mock_circle:
            Buildsheet(self.shed, layout=layout).generate()

        marked_elements = [call.args[2] for call in mock_circle.call_args_list]
        self.assertEqual(marked_elements.count("shared_option_mark"), 1)

    def test_empty_direct_selection_disables_a_legacy_mapping(self):
        from unittest.mock import patch

        from inventory.models import BuildsheetLayout

        option = ShedOption.objects.create(name="Ridge Vent", code="SORV")
        ShedOptionAssignment.objects.create(shed=self.shed, option=option)
        layout = BuildsheetLayout.objects.create(
            name="Cleared Direct Option Layout",
            layout_data={
                "Ridge Vent": {
                    "type": "circle",
                    "x": 500,
                    "y": 600,
                    "w": 120,
                    "h": 60,
                    "text": "",
                    "shed_option_ids": [],
                },
            },
        )

        with patch.object(Buildsheet, "circle_option", autospec=True) as mock_circle:
            Buildsheet(self.shed, layout=layout).generate()

        marked_elements = [call.args[2] for call in mock_circle.call_args_list]
        self.assertNotIn("Ridge Vent", marked_elements)

    def test_layout_includes_shed_attribute_anchor_defaults(self):
        from inventory.models import BuildsheetLayout

        layout = BuildsheetLayout.objects.create(name="Anchor Defaults", layout_data={})
        bs = Buildsheet(self.shed, layout=layout)

        self.assertIn("attr_serial", bs._effective_elements)
        self.assertIn("attr_pickup_date", bs._effective_elements)
        self.assertIn("attr_color_column_doors", bs._effective_elements)
        self.assertIn("attr_color_row_Whi", bs._effective_elements)
        self.assertEqual(bs._effective_elements["NED"]["anchor"], "center")
        self.assertEqual(bs._effective_elements["attr_serial"]["anchor"], "bottom_left")
        self.assertEqual(
            bs._effective_elements["attr_color_column_doors"]["anchor"],
            "bottom_left",
        )

    def test_draw_element_honors_anchor_geometry(self):
        from unittest.mock import Mock

        bs = Buildsheet(self.shed, show_layout_bounds=True)
        canvas = Mock()

        bs.draw_element(
            canvas,
            {"type": "circle", "anchor": "center", "x": 100, "y": 200, "w": 40, "h": 20, "text": ""},
        )
        scaled_x, scaled_y, scaled_w, scaled_h = bs.translate_coords(100, 200, 40, 20)
        canvas.ellipse.assert_called_once_with(
            scaled_x - scaled_w / 2,
            scaled_y - scaled_h / 2,
            scaled_x + scaled_w / 2,
            scaled_y + scaled_h / 2,
        )

        canvas.reset_mock()
        bs.draw_element(
            canvas,
            {"type": "box", "anchor": "bottom_left", "x": 100, "y": 200, "w": 40, "h": 20, "text": ""},
        )
        canvas.rect.assert_called_once_with(scaled_x, scaled_y, scaled_w, scaled_h)

    def test_layout_overrides_color_grid_axis_coordinates(self):
        from inventory.models import BuildsheetLayout

        layout = BuildsheetLayout.objects.create(
            name="Color Axis Override",
            layout_data={
                "attr_color_column_siding": {
                    "type": "circle",
                    "x": 4321,
                    "y": 2455,
                    "w": 120,
                    "h": 70,
                    "text": "",
                },
                "attr_color_row_Whi": {
                    "type": "circle",
                    "x": 877,
                    "y": 1234,
                    "w": 120,
                    "h": 70,
                    "text": "",
                },
            },
        )

        bs = Buildsheet(self.shed, layout=layout)
        x, y = bs.get_color_coords("Whi", "siding")
        self.assertEqual(x, 4321)
        self.assertEqual(y, 1234)

    def test_color_box_uses_column_and_row_intersection_geometry(self):
        from inventory.models import BuildsheetLayout

        layout = BuildsheetLayout.objects.create(
            name="Color Cell Geometry",
            layout_data={
                "attr_color_column_trim": {
                    "type": "box",
                    "anchor": "bottom_left",
                    "x": 1001,
                    "y": 9999,
                    "w": 130,
                    "h": 999,
                    "text": "",
                },
                "attr_color_row_Black": {
                    "type": "box",
                    "anchor": "bottom_left",
                    "x": 9999,
                    "y": 2315,
                    "w": 999,
                    "h": 80,
                    "text": "",
                },
            },
        )

        elem = Buildsheet(self.shed, layout=layout).get_color_box_element("Black", "trim")

        self.assertEqual(elem["x"], 1001)
        self.assertEqual(elem["y"], 2315)
        self.assertEqual(elem["w"], 130)
        self.assertEqual(elem["h"], 80)

    def test_top_color_row_uses_column_box_geometry(self):
        from inventory.models import BuildsheetLayout

        layout = BuildsheetLayout.objects.create(
            name="Top Color Row Geometry",
            layout_data={
                "attr_color_column_doors": {
                    "type": "box",
                    "anchor": "bottom_left",
                    "x": 1245,
                    "y": 2445,
                    "w": 120,
                    "h": 70,
                    "text": "",
                },
                "attr_color_row_Avoc": {
                    "type": "box",
                    "anchor": "bottom_left",
                    "x": 880,
                    "y": 2455,
                    "w": 120,
                    "h": 70,
                    "text": "",
                },
            },
        )

        elem = Buildsheet(self.shed, layout=layout).get_color_box_element("Avoc", "doors")

        self.assertEqual(elem["x"], 1245)
        self.assertEqual(elem["y"], 2445)
        self.assertEqual(elem["w"], 120)
        self.assertEqual(elem["h"], 70)

    def test_debug_color_bounds_use_derived_cells_not_axis_boxes(self):
        from unittest.mock import patch

        from inventory.models import BuildsheetLayout

        layout = BuildsheetLayout.objects.create(
            name="Debug Color Bounds",
            layout_data={
                "attr_color_column_trim": {
                    "type": "box",
                    "anchor": "bottom_left",
                    "x": 1001,
                    "y": 2455,
                    "w": 130,
                    "h": 70,
                    "text": "",
                },
                "attr_color_row_Black": {
                    "type": "box",
                    "anchor": "bottom_left",
                    "x": 877,
                    "y": 2315,
                    "w": 120,
                    "h": 80,
                    "text": "",
                },
            },
        )
        bs = Buildsheet(self.shed, layout=layout, show_layout_bounds=True)
        drawn_rects = []

        def _record_rect(self_canvas, x, y, w, h, *args):
            drawn_rects.append((x, y, w, h))

        with patch(
            "reportlab.pdfgen.canvas.Canvas.rect",
            autospec=True,
            side_effect=_record_rect,
        ):
            c = canvas.Canvas(BytesIO(), pagesize=(bs.TARGET_WIDTH, bs.TARGET_HEIGHT))
            bs.draw_static_layout_elements(c)

        expected = bs.translate_coords(1001, 2315, 130, 80)
        self.assertIn(expected, drawn_rects)

    def test_selected_color_fill_matches_debug_bound(self):
        from unittest.mock import patch

        from inventory.models import BuildsheetLayout

        layout = BuildsheetLayout.objects.create(
            name="Selected Color Geometry",
            layout_data={
                "attr_color_column_trim": {
                    "type": "box",
                    "anchor": "bottom_left",
                    "x": 1001,
                    "y": 2455,
                    "w": 130,
                    "h": 70,
                    "text": "",
                },
                "attr_color_row_Black": {
                    "type": "box",
                    "anchor": "bottom_left",
                    "x": 877,
                    "y": 2315,
                    "w": 120,
                    "h": 80,
                    "text": "",
                },
            },
        )
        bs = Buildsheet(self.shed, layout=layout, show_layout_bounds=True)
        drawn_rects = []

        def _record_rect(self_canvas, x, y, w, h, *args):
            drawn_rects.append((x, y, w, h, args))

        with patch(
            "reportlab.pdfgen.canvas.Canvas.rect",
            autospec=True,
            side_effect=_record_rect,
        ):
            c = canvas.Canvas(BytesIO(), pagesize=(bs.TARGET_WIDTH, bs.TARGET_HEIGHT))
            bs.draw_color_selection(c, "Black", "trim")
            bs.draw_color_layout_bounds(c)

        debug_rect = bs.translate_coords(1001, 2315, 130, 80)
        self.assertIn((*debug_rect, (0, 1)), drawn_rects)
        self.assertIn((*debug_rect, ()), drawn_rects)

    def test_selected_top_color_fill_matches_column_bound(self):
        from unittest.mock import patch

        from inventory.models import BuildsheetLayout

        layout = BuildsheetLayout.objects.create(
            name="Selected Top Color Geometry",
            layout_data={
                "attr_color_column_doors": {
                    "type": "box",
                    "anchor": "bottom_left",
                    "x": 1245,
                    "y": 2445,
                    "w": 120,
                    "h": 70,
                    "text": "",
                },
                "attr_color_row_Avoc": {
                    "type": "box",
                    "anchor": "bottom_left",
                    "x": 880,
                    "y": 2455,
                    "w": 120,
                    "h": 70,
                    "text": "",
                },
            },
        )
        bs = Buildsheet(self.shed, layout=layout, show_layout_bounds=True)
        drawn_rects = []

        def _record_rect(self_canvas, x, y, w, h, *args):
            drawn_rects.append((x, y, w, h, args))

        with patch(
            "reportlab.pdfgen.canvas.Canvas.rect",
            autospec=True,
            side_effect=_record_rect,
        ):
            c = canvas.Canvas(BytesIO(), pagesize=(bs.TARGET_WIDTH, bs.TARGET_HEIGHT))
            bs.draw_color_selection(c, "Avoc", "doors")
            bs.draw_color_layout_bounds(c)

        debug_rect = bs.translate_coords(1245, 2445, 120, 70)
        old_row_rect = bs.translate_coords(1245, 2455, 120, 70)
        self.assertIn((*debug_rect, (0, 1)), drawn_rects)
        self.assertIn((*debug_rect, ()), drawn_rects)
        self.assertNotIn((*old_row_rect, (0, 1)), drawn_rects)

    # ------------------------------------------------------------------
    # Static elements (box/text) are drawn when layout is active
    # ------------------------------------------------------------------
    def test_static_text_element_is_rendered(self):
        from unittest.mock import patch

        from inventory.models import BuildsheetLayout

        layout = BuildsheetLayout.objects.create(
            name="With Static Text",
            layout_data={
                "MyLabel": {"type": "text", "x": 500, "y": 1000, "w": 200, "h": 40, "text": "CUSTOM LABEL"},
            },
            is_default=False,
        )

        drawn_strings = []

        def _record(self_canvas, x, y, text):
            drawn_strings.append(text)

        with patch("reportlab.pdfgen.canvas.Canvas.drawCentredString", autospec=True, side_effect=_record):
            bs = Buildsheet(self.shed, layout=layout)
            bs.generate()

        self.assertIn("CUSTOM LABEL", drawn_strings)

    def test_dynamic_text_elements_resolve_shed_values(self):
        from unittest.mock import patch

        from inventory.models import BuildsheetLayout

        layout = BuildsheetLayout.objects.create(
            name="Dynamic Text",
            layout_data={
                "DynamicLabel": {
                    "type": "text",
                    "x": 500,
                    "y": 1000,
                    "w": 200,
                    "h": 40,
                    "text": "{{serial}} - {{siding_color}}",
                },
            },
        )
        drawn_strings = []

        def _record(self_canvas, x, y, text):
            drawn_strings.append(text)

        with patch(
            "reportlab.pdfgen.canvas.Canvas.drawCentredString",
            autospec=True,
            side_effect=_record,
        ):
            Buildsheet(self.shed, layout=layout).generate()

        self.assertIn("LS000200 - White", drawn_strings)

    def test_window_box_color_text_stays_blank_without_window_box(self):
        from unittest.mock import patch

        from inventory.models import BuildsheetLayout

        self.shed.window_trim_color = "Black"
        self.shed.save(update_fields=["window_trim_color"])
        layout = BuildsheetLayout.objects.create(
            name="Window Box Color Without Window Box",
            layout_data={
                "WindowBoxColor": {
                    "type": "text",
                    "x": 500,
                    "y": 1000,
                    "w": 200,
                    "h": 40,
                    "text": "{{window_box_color}}",
                },
                "WindowGridColor": {
                    "type": "text",
                    "x": 500,
                    "y": 1050,
                    "w": 200,
                    "h": 40,
                    "text": "{{window_grid_color}}",
                },
            },
        )
        drawn_strings = []

        def _record(self_canvas, x, y, text):
            drawn_strings.append(text)

        with patch(
            "reportlab.pdfgen.canvas.Canvas.drawCentredString",
            autospec=True,
            side_effect=_record,
        ):
            Buildsheet(self.shed, layout=layout).generate()

        self.assertEqual(drawn_strings, [])

    def test_window_box_color_text_uses_window_box_assignment_color(self):
        from unittest.mock import patch

        from inventory.models import BuildsheetLayout

        self.shed.window_trim_color = "Black"
        self.shed.save(update_fields=["window_trim_color"])
        window_box = ShedOption.objects.create(name="Window Box", code="SOWB")
        ShedOptionAssignment.objects.create(
            shed=self.shed, option=window_box, color="Whi"
        )
        layout = BuildsheetLayout.objects.create(
            name="Window Box Color With Window Box",
            layout_data={
                "WindowBoxColor": {
                    "type": "text",
                    "x": 500,
                    "y": 1000,
                    "w": 200,
                    "h": 40,
                    "text": "{{window_box_color}}",
                },
            },
        )
        drawn_strings = []

        def _record(self_canvas, x, y, text):
            drawn_strings.append(text)

        with patch(
            "reportlab.pdfgen.canvas.Canvas.drawCentredString",
            autospec=True,
            side_effect=_record,
        ):
            Buildsheet(self.shed, layout=layout).generate()

        self.assertIn("White", drawn_strings)

    def test_window_grid_color_text_uses_window_box_assignment_value(self):
        from unittest.mock import patch

        from inventory.models import BuildsheetLayout

        window_box = ShedOption.objects.create(name="Window Box", code="SOWB")
        ShedOptionAssignment.objects.create(
            shed=self.shed, option=window_box, window_grid_color="Brown"
        )
        layout = BuildsheetLayout.objects.create(
            name="Window Grid Color",
            layout_data={
                "WindowGridColor": {
                    "type": "text",
                    "x": 500,
                    "y": 1000,
                    "w": 200,
                    "h": 40,
                    "text": "{{window_grid_color}}",
                },
            },
        )
        drawn_strings = []

        def _record(self_canvas, x, y, text):
            drawn_strings.append(text)

        with patch(
            "reportlab.pdfgen.canvas.Canvas.drawCentredString",
            autospec=True,
            side_effect=_record,
        ):
            Buildsheet(self.shed, layout=layout).generate()

        self.assertIn("Brown", drawn_strings)

    def test_circle_elements_not_drawn_as_static(self):
        """draw_static_layout_elements must only draw box/text, not circle."""
        from unittest.mock import patch

        from inventory.models import BuildsheetLayout

        layout = BuildsheetLayout.objects.create(
            name="Circle Only",
            layout_data={
                "SomeCircle": {"type": "circle", "x": 500, "y": 1000, "w": 100, "h": 50, "text": ""},
            },
            is_default=False,
        )

        centred_calls = []

        def _record(self_canvas, x, y, text):
            centred_calls.append(text)

        from reportlab.pdfgen import canvas as rl_canvas

        with patch("reportlab.pdfgen.canvas.Canvas.drawCentredString", autospec=True, side_effect=_record):
            bs = Buildsheet(self.shed, layout=layout)
            c = rl_canvas.Canvas(bs.buffer, pagesize=(bs.TARGET_WIDTH, bs.TARGET_HEIGHT))
            bs.draw_static_layout_elements(c)

        # Circle element should not have produced a drawCentredString call
        self.assertNotIn("SomeCircle", centred_calls)

    def test_static_box_elements_only_render_when_bounds_enabled(self):
        from unittest.mock import patch

        from inventory.models import BuildsheetLayout

        layout = BuildsheetLayout.objects.create(
            name="Static Box Toggle",
            layout_data={
                "BoxOnly": {
                    "type": "box",
                    "anchor": "bottom_left",
                    "x": 500,
                    "y": 1000,
                    "w": 150,
                    "h": 80,
                    "text": "",
                },
            },
            is_default=False,
        )

        bs_hidden = Buildsheet(self.shed, layout=layout, show_layout_bounds=False)
        c_hidden = canvas.Canvas(
            bs_hidden.buffer, pagesize=(bs_hidden.TARGET_WIDTH, bs_hidden.TARGET_HEIGHT)
        )
        with patch.object(c_hidden, "rect", wraps=c_hidden.rect) as hidden_rect:
            bs_hidden.draw_static_layout_elements(c_hidden)
        self.assertEqual(hidden_rect.call_count, 0)

        bs_shown = Buildsheet(self.shed, layout=layout, show_layout_bounds=True)
        c_shown = canvas.Canvas(
            bs_shown.buffer, pagesize=(bs_shown.TARGET_WIDTH, bs_shown.TARGET_HEIGHT)
        )
        with patch.object(c_shown, "rect", wraps=c_shown.rect) as shown_rect:
            bs_shown.draw_static_layout_elements(c_shown)
        self.assertGreater(shown_rect.call_count, 0)

    # ------------------------------------------------------------------
    # filled_form view uses default layout when one is marked is_default
    # ------------------------------------------------------------------
    def test_filled_form_uses_default_layout(self):
        from unittest.mock import patch

        from inventory.models import BuildsheetLayout

        layout = BuildsheetLayout.objects.create(
            name="Default Layout",
            layout_data={
                "NED": {"type": "circle", "x": 123, "y": 456, "w": 100, "h": 50, "text": ""},
            },
            is_default=True,
        )

        constructed_layouts = []
        real_init = Buildsheet.__init__

        def capturing_init(self_bs, shed, layout=None, show_layout_bounds=False):
            constructed_layouts.append(layout)
            real_init(
                self_bs,
                shed,
                layout=layout,
                show_layout_bounds=show_layout_bounds,
            )

        User.objects.create_user(username="testuser3", password="testpass")
        self.client.login(username="testuser3", password="testpass")

        with patch.object(Buildsheet, "__init__", capturing_init):
            response = self.client.get(
                reverse("filled_form", args=[self.shed.pk])
            )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(any(lay is not None for lay in constructed_layouts))
        used_layout = next((lay for lay in constructed_layouts if lay is not None), None)
        self.assertEqual(used_layout.pk, layout.pk)

    def test_filled_form_no_default_layout_still_works(self):
        """When no default layout exists the view must still return a valid PDF."""
        from inventory.models import BuildsheetLayout

        BuildsheetLayout.objects.filter(is_default=True).update(is_default=False)

        User.objects.create_user(username="testuser4", password="testpass")
        self.client.login(username="testuser4", password="testpass")
        response = self.client.get(reverse("filled_form", args=[self.shed.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")

    def test_uploaded_pdf_template_is_used_as_first_page_background(self):
        from inventory.models import BuildsheetLayout

        media_root = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(media_root, ignore_errors=True))

        with override_settings(MEDIA_ROOT=media_root):
            layout = BuildsheetLayout.objects.create(
                name="Uploaded PDF",
                layout_data={
                    "MyLabel": {
                        "type": "text",
                        "x": 500,
                        "y": 1000,
                        "w": 200,
                        "h": 40,
                        "text": "OVERLAY TEXT",
                    },
                },
            )
            layout.background_pdf.save(
                "template.pdf",
                ContentFile(_pdf_bytes("UPLOADED TEMPLATE")),
                save=True,
            )

            pdf_buffer = Buildsheet(self.shed, layout=layout).generate()

        reader = PdfReader(pdf_buffer)
        self.assertGreaterEqual(len(reader.pages), 2)
        first_page_text = reader.pages[0].extract_text()
        self.assertIn("UPLOADED TEMPLATE", first_page_text)
        self.assertIn("OVERLAY TEXT", first_page_text)

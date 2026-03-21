# file: inventory/tests/test_buildsheet_generation.py
"""
Tests for buildsheet PDF generation, ensuring the image file path is resolved correctly.
"""
import os

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from inventory.buildsheet_tool import Buildsheet
from inventory.models import Shed

User = get_user_model()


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


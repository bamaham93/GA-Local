# inventory/tests/test_buildsheet_translation.py

from django.test import TestCase
from inventory.buildsheet_tool import Buildsheet
from inventory.models import Shed


class BuildsheetTranslationTests(TestCase):
    """
    Tests for the coordinate translation system in the buildsheet.
    
    The buildsheet now generates PDFs at standard letter size (8.5" x 11")
    instead of the original custom size (2478 x 3228 points).
    """
    
    def test_scale_factors_calculated(self):
        """Verify scale factors are calculated correctly in __init__"""
        # Create a minimal shed for testing
        shed = Shed(
            serial="TEST001",
            width=10,
            length=12,
            style="MBarn",
        )
        shed.save()
        
        bs = Buildsheet(shed)
        
        # Expected scale factors
        expected_scale_x = 612 / 2478  # TARGET_WIDTH / ORIGINAL_WIDTH
        expected_scale_y = 792 / 3228  # TARGET_HEIGHT / ORIGINAL_HEIGHT
        
        self.assertAlmostEqual(bs.scale_x, expected_scale_x, places=6)
        self.assertAlmostEqual(bs.scale_y, expected_scale_y, places=6)
    
    def test_translate_coords_without_dimensions(self):
        """Test coordinate translation for points (x, y only)"""
        shed = Shed(
            serial="TEST002",
            width=10,
            length=12,
            style="MBarn",
        )
        shed.save()
        
        bs = Buildsheet(shed)
        
        # Test translating a point
        orig_x, orig_y = 1000, 2000
        scaled_x, scaled_y = bs.translate_coords(orig_x, orig_y)
        
        # Verify scaling
        self.assertAlmostEqual(scaled_x, orig_x * bs.scale_x, places=6)
        self.assertAlmostEqual(scaled_y, orig_y * bs.scale_y, places=6)
    
    def test_translate_coords_with_dimensions(self):
        """Test coordinate translation for rectangles (x, y, width, height)"""
        shed = Shed(
            serial="TEST003",
            width=10,
            length=12,
            style="MBarn",
        )
        shed.save()
        
        bs = Buildsheet(shed)
        
        # Test translating a rectangle
        orig_x, orig_y, orig_w, orig_h = 1000, 2000, 500, 100
        scaled_x, scaled_y, scaled_w, scaled_h = bs.translate_coords(
            orig_x, orig_y, orig_w, orig_h
        )
        
        # Verify scaling
        self.assertAlmostEqual(scaled_x, orig_x * bs.scale_x, places=6)
        self.assertAlmostEqual(scaled_y, orig_y * bs.scale_y, places=6)
        self.assertAlmostEqual(scaled_w, orig_w * bs.scale_x, places=6)
        self.assertAlmostEqual(scaled_h, orig_h * bs.scale_y, places=6)
    
    def test_target_dimensions_are_letter_size(self):
        """Verify target dimensions match standard letter size"""
        shed = Shed(
            serial="TEST004",
            width=10,
            length=12,
            style="MBarn",
        )
        shed.save()
        
        bs = Buildsheet(shed)
        
        # Letter size: 8.5" x 11" = 612 x 792 points
        self.assertEqual(bs.TARGET_WIDTH, 612)
        self.assertEqual(bs.TARGET_HEIGHT, 792)
        
    def test_original_dimensions_preserved(self):
        """Verify original dimensions are preserved as constants"""
        shed = Shed(
            serial="TEST005",
            width=10,
            length=12,
            style="MBarn",
        )
        shed.save()
        
        bs = Buildsheet(shed)
        
        # Original custom size
        self.assertEqual(bs.ORIGINAL_WIDTH, 2478)
        self.assertEqual(bs.ORIGINAL_HEIGHT, 3228)

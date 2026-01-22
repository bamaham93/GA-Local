"""
Tests for automatic serial number generation.
"""
from datetime import datetime

from django.test import TestCase

from inventory.models import Shed


class AutoSerialGenerationTests(TestCase):
    """Test automatic serial number generation for sheds."""

    def test_generate_next_serial_first_shed(self):
        """First shed of the year should get 001."""
        year = 2026
        serial = Shed.generate_next_serial(year=year)
        self.assertEqual(serial, "LS26-4-001")

    def test_generate_next_serial_increments(self):
        """Each new shed should increment the counter."""
        year = 2026
        
        # Create first shed manually
        shed1 = Shed.objects.create(
            serial="LS26-4-001",
            width=Shed.Width.W10,
            length=Shed.Length.L12,
            style=Shed.Style.MONTEREY,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.DUAL_BLACK,
            status=Shed.Status.INVENTORY
        )
        
        # Next serial should be 002
        serial = Shed.generate_next_serial(year=year)
        self.assertEqual(serial, "LS26-4-002")
        
        # Create another shed
        shed2 = Shed.objects.create(
            serial="LS26-4-002",
            width=Shed.Width.W10,
            length=Shed.Length.L12,
            style=Shed.Style.MONTEREY,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.DUAL_BLACK,
            status=Shed.Status.INVENTORY
        )
        
        # Next serial should be 003
        serial = Shed.generate_next_serial(year=year)
        self.assertEqual(serial, "LS26-4-003")

    def test_auto_generate_on_save_with_blank_serial(self):
        """Serial should be auto-generated when saving with blank serial."""
        year = datetime.now().year
        year_suffix = str(year)[-2:]
        
        shed = Shed(
            serial="",  # Blank serial
            width=Shed.Width.W10,
            length=Shed.Length.L12,
            style=Shed.Style.MONTEREY,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.DUAL_BLACK,
            status=Shed.Status.INVENTORY
        )
        shed.save()
        
        # Should have auto-generated serial
        self.assertTrue(shed.serial.startswith(f"LS{year_suffix}-4-"))
        self.assertRegex(shed.serial, r"LS\d{2}-4-\d{3}")

    def test_manual_serial_not_overridden(self):
        """Manual serial should not be overridden by auto-generation."""
        shed = Shed(
            serial="CUSTOM-001",
            width=Shed.Width.W10,
            length=Shed.Length.L12,
            style=Shed.Style.MONTEREY,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.DUAL_BLACK,
            status=Shed.Status.INVENTORY
        )
        shed.save()
        
        # Should keep the manual serial
        self.assertEqual(shed.serial, "CUSTOM-001")

    def test_serial_respects_year_separation(self):
        """Sheds from different years should have separate counters."""
        # Create shed for 2025
        shed_2025 = Shed.objects.create(
            serial="LS25-4-001",
            width=Shed.Width.W10,
            length=Shed.Length.L12,
            style=Shed.Style.MONTEREY,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.DUAL_BLACK,
            status=Shed.Status.INVENTORY
        )
        
        # Create shed for 2026 should start at 001
        serial_2026 = Shed.generate_next_serial(year=2026)
        self.assertEqual(serial_2026, "LS26-4-001")
        
        # Adding another 2025 shed should continue from 001
        serial_2025_next = Shed.generate_next_serial(year=2025)
        self.assertEqual(serial_2025_next, "LS25-4-002")

    def test_handles_non_sequential_numbers(self):
        """Should find the highest number even if there are gaps."""
        year = 2026
        
        # Create sheds with gaps (001, 003, 005)
        for num in [1, 3, 5]:
            Shed.objects.create(
                serial=f"LS26-4-{num:03d}",
                width=Shed.Width.W10,
                length=Shed.Length.L12,
                style=Shed.Style.MONTEREY,
                siding_color=Shed.Color.WHITE,
                trim_color=Shed.Color.BLACK,
                roofing_color=Shed.RoofingColor.DUAL_BLACK,
                status=Shed.Status.INVENTORY
            )
        
        # Next serial should be 006 (highest + 1)
        serial = Shed.generate_next_serial(year=year)
        self.assertEqual(serial, "LS26-4-006")

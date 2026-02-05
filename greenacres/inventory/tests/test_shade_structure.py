# file: inventory/tests/test_shade_structure.py
"""
Tests for the ShadeStructure model.
ShadeStructure is simpler than Shed - no options, no status tracking.
"""
from django.test import TestCase
from inventory.models import ShadeStructure


class ShadeStructureModelTest(TestCase):
    """Test basic ShadeStructure model functionality."""

    def test_create_shade_structure_minimal(self):
        """Test creating a shade structure with required fields only."""
        structure = ShadeStructure.objects.create(
            width="10",
            length="12",
            structure_style=ShadeStructure.StructureStyle.PAVILION,
            shape=ShadeStructure.Shape.RECTANGLE,
        )
        self.assertEqual(structure.width, "10")
        self.assertEqual(structure.length, "12")
        self.assertEqual(structure.structure_style, "PAV")
        self.assertEqual(structure.shape, "RECT")
        self.assertFalse(structure.kit)
        self.assertIsNone(structure.kit_width)
        self.assertIsNone(structure.kit_length)
        self.assertIsNone(structure.customer_code)

    def test_create_shade_structure_with_customer_code(self):
        """Test creating a shade structure with customer code."""
        structure = ShadeStructure.objects.create(
            width="10",
            length="12",
            structure_style=ShadeStructure.StructureStyle.PAVILION,
            shape=ShadeStructure.Shape.OCTAGON,
            customer_code="CUST123",
        )
        self.assertEqual(structure.customer_code, "CUST123")

    def test_create_shade_structure_with_kit(self):
        """Test creating a shade structure with kit fields."""
        structure = ShadeStructure.objects.create(
            width="12",
            length="16",
            structure_style=ShadeStructure.StructureStyle.PERGOLA,
            shape=ShadeStructure.Shape.OVAL,
            kit=True,
            kit_width="10",
            kit_length="14",
        )
        self.assertTrue(structure.kit)
        self.assertEqual(structure.kit_width, "10")
        self.assertEqual(structure.kit_length, "14")

    def test_shade_structure_str_representation(self):
        """Test the string representation of a shade structure."""
        structure = ShadeStructure.objects.create(
            width="10",
            length="12",
            structure_style=ShadeStructure.StructureStyle.PAVILION,
            shape=ShadeStructure.Shape.RECTANGLE,
        )
        expected = "Pavilion 10x12"
        self.assertEqual(str(structure), expected)

    def test_shade_structure_str_representation_with_kit(self):
        """Test the string representation includes kit suffix."""
        structure = ShadeStructure.objects.create(
            width="10",
            length="12",
            structure_style=ShadeStructure.StructureStyle.GAZEBO,
            shape=ShadeStructure.Shape.DODECAGON,
            kit=True,
        )
        expected = "Gazebo 10x12 (Kit)"
        self.assertEqual(str(structure), expected)

    def test_structure_style_display_name(self):
        """Test that get_structure_style_display returns the proper display name."""
        structure = ShadeStructure.objects.create(
            width="12",
            length="16",
            structure_style=ShadeStructure.StructureStyle.PERGOLA,
            shape=ShadeStructure.Shape.RECTANGLE,
        )
        self.assertEqual(structure.get_structure_style_display(), "Pergola")

    def test_shape_display_name(self):
        """Test that get_shape_display returns the proper display name."""
        structure = ShadeStructure.objects.create(
            width="12",
            length="16",
            structure_style=ShadeStructure.StructureStyle.PAVILION,
            shape=ShadeStructure.Shape.OCTAGON,
        )
        self.assertEqual(structure.get_shape_display(), "Octagon")

    def test_all_structure_style_choices(self):
        """Test creating structures with all structure_style options."""
        styles = [
            ShadeStructure.StructureStyle.PAVILION,
            ShadeStructure.StructureStyle.PERGOLA,
            ShadeStructure.StructureStyle.GAZEBO,
            ShadeStructure.StructureStyle.CUSTOM,
        ]
        for style in styles:
            structure = ShadeStructure.objects.create(
                width="10",
                length="12",
                structure_style=style,
                shape=ShadeStructure.Shape.RECTANGLE,
            )
            self.assertIsNotNone(structure.pk)
            self.assertEqual(structure.structure_style, style.value)

    def test_all_shape_choices(self):
        """Test creating structures with all shape options."""
        shapes = [
            ShadeStructure.Shape.DODECAGON,
            ShadeStructure.Shape.OCTAGON,
            ShadeStructure.Shape.OVAL,
            ShadeStructure.Shape.RECTANGLE,
        ]
        for shape in shapes:
            structure = ShadeStructure.objects.create(
                width="10",
                length="12",
                structure_style=ShadeStructure.StructureStyle.PAVILION,
                shape=shape,
            )
            self.assertIsNotNone(structure.pk)
            self.assertEqual(structure.shape, shape.value)

    def test_flexible_width_and_length(self):
        """Test that width and length accept any values (no choices restriction)."""
        # Test standard dimensions
        structure1 = ShadeStructure.objects.create(
            width="6",
            length="36",
            structure_style=ShadeStructure.StructureStyle.CUSTOM,
            shape=ShadeStructure.Shape.RECTANGLE,
        )
        self.assertEqual(structure1.width, "6")
        self.assertEqual(structure1.length, "36")

        # Test non-standard dimensions
        structure2 = ShadeStructure.objects.create(
            width="11.5",
            length="22.75",
            structure_style=ShadeStructure.StructureStyle.PAVILION,
            shape=ShadeStructure.Shape.OVAL,
        )
        self.assertEqual(structure2.width, "11.5")
        self.assertEqual(structure2.length, "22.75")

        # Test unusual dimensions
        structure3 = ShadeStructure.objects.create(
            width="15",
            length="40",
            structure_style=ShadeStructure.StructureStyle.PERGOLA,
            shape=ShadeStructure.Shape.OCTAGON,
        )
        self.assertEqual(structure3.width, "15")
        self.assertEqual(structure3.length, "40")

    def test_kit_without_kit_dimensions(self):
        """Test that kit can be True without specifying kit dimensions."""
        structure = ShadeStructure.objects.create(
            width="12",
            length="16",
            structure_style=ShadeStructure.StructureStyle.PAVILION,
            shape=ShadeStructure.Shape.RECTANGLE,
            kit=True,
        )
        self.assertTrue(structure.kit)
        self.assertIsNone(structure.kit_width)
        self.assertIsNone(structure.kit_length)

    def test_kit_with_only_kit_width(self):
        """Test that kit can specify only kit_width."""
        structure = ShadeStructure.objects.create(
            width="12",
            length="16",
            structure_style=ShadeStructure.StructureStyle.PAVILION,
            shape=ShadeStructure.Shape.DODECAGON,
            kit=True,
            kit_width="10",
        )
        self.assertTrue(structure.kit)
        self.assertEqual(structure.kit_width, "10")
        self.assertIsNone(structure.kit_length)

    def test_kit_with_only_kit_length(self):
        """Test that kit can specify only kit_length."""
        structure = ShadeStructure.objects.create(
            width="12",
            length="16",
            structure_style=ShadeStructure.StructureStyle.PAVILION,
            shape=ShadeStructure.Shape.OVAL,
            kit=True,
            kit_length="14",
        )
        self.assertTrue(structure.kit)
        self.assertIsNone(structure.kit_width)
        self.assertEqual(structure.kit_length, "14")

    def test_flexible_kit_dimensions(self):
        """Test that kit dimensions can be any values (no choices restriction)."""
        structure = ShadeStructure.objects.create(
            width="14.5",
            length="28.25",
            structure_style=ShadeStructure.StructureStyle.GAZEBO,
            shape=ShadeStructure.Shape.OCTAGON,
            kit=True,
            kit_width="12.5",
            kit_length="24.75",
        )
        self.assertEqual(structure.kit_width, "12.5")
        self.assertEqual(structure.kit_length, "24.75")

    def test_shade_structure_with_truck_load(self):
        """Test creating a shade structure associated with a TruckLoad."""
        from inventory.models import TruckLoad

        truck_load = TruckLoad.objects.create(year=2026, load_number=5)
        structure = ShadeStructure.objects.create(
            width="10",
            length="12",
            structure_style=ShadeStructure.StructureStyle.PAVILION,
            shape=ShadeStructure.Shape.RECTANGLE,
            load=truck_load,
        )
        self.assertEqual(structure.load, truck_load)
        self.assertIn(structure, truck_load.shade_structures.all())

    def test_shade_structure_load_null(self):
        """Test that load field can be null."""
        structure = ShadeStructure.objects.create(
            width="10",
            length="12",
            structure_style=ShadeStructure.StructureStyle.GAZEBO,
            shape=ShadeStructure.Shape.OCTAGON,
        )
        self.assertIsNone(structure.load)

    def test_truck_load_delete_sets_load_null(self):
        """Test that deleting a TruckLoad sets load to NULL on ShadeStructure."""
        from inventory.models import TruckLoad

        truck_load = TruckLoad.objects.create(year=2026, load_number=10)
        structure = ShadeStructure.objects.create(
            width="14",
            length="20",
            structure_style=ShadeStructure.StructureStyle.PERGOLA,
            shape=ShadeStructure.Shape.OVAL,
            load=truck_load,
        )
        load_id = truck_load.id
        truck_load.delete()

        # Refresh the structure from the database
        structure.refresh_from_db()
        self.assertIsNone(structure.load)

    def test_truck_load_shade_structure_count(self):
        """Test counting shade structures on a TruckLoad."""
        from inventory.models import TruckLoad

        truck_load = TruckLoad.objects.create(year=2026, load_number=15)

        # Create multiple shade structures for this load
        for i in range(3):
            ShadeStructure.objects.create(
                width=str(10 + i),
                length=str(12 + i),
                structure_style=ShadeStructure.StructureStyle.PAVILION,
                shape=ShadeStructure.Shape.RECTANGLE,
                load=truck_load,
            )

        self.assertEqual(truck_load.shade_structures.count(), 3)

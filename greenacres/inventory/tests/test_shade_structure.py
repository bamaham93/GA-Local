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
            width=ShadeStructure.Width.W10,
            length=ShadeStructure.Length.L12,
            shape=ShadeStructure.Shape.PAVILION,
        )
        self.assertEqual(structure.width, "10")
        self.assertEqual(structure.length, "12")
        self.assertEqual(structure.shape, "PAV")
        self.assertFalse(structure.kit)
        self.assertIsNone(structure.kit_width)
        self.assertIsNone(structure.kit_length)
    
    def test_create_shade_structure_with_kit(self):
        """Test creating a shade structure with kit fields."""
        structure = ShadeStructure.objects.create(
            width=ShadeStructure.Width.W12,
            length=ShadeStructure.Length.L16,
            shape=ShadeStructure.Shape.PERGOLA,
            kit=True,
            kit_width=ShadeStructure.Width.W10,
            kit_length=ShadeStructure.Length.L14,
        )
        self.assertTrue(structure.kit)
        self.assertEqual(structure.kit_width, "10")
        self.assertEqual(structure.kit_length, "14")
    
    def test_shade_structure_str_representation(self):
        """Test the string representation of a shade structure."""
        structure = ShadeStructure.objects.create(
            width=ShadeStructure.Width.W10,
            length=ShadeStructure.Length.L12,
            shape=ShadeStructure.Shape.PAVILION,
        )
        expected = "Pavilion 10x12"
        self.assertEqual(str(structure), expected)
    
    def test_shade_structure_str_representation_with_kit(self):
        """Test the string representation includes kit suffix."""
        structure = ShadeStructure.objects.create(
            width=ShadeStructure.Width.W10,
            length=ShadeStructure.Length.L12,
            shape=ShadeStructure.Shape.GAZEBO,
            kit=True,
        )
        expected = "Gazebo 10x12 (Kit)"
        self.assertEqual(str(structure), expected)
    
    def test_shape_display_name(self):
        """Test that get_shape_display returns the proper display name."""
        structure = ShadeStructure.objects.create(
            width=ShadeStructure.Width.W12,
            length=ShadeStructure.Length.L16,
            shape=ShadeStructure.Shape.LOUVERED,
        )
        self.assertEqual(structure.get_shape_display(), "Louvered")
    
    def test_all_shape_choices(self):
        """Test creating structures with all shape options."""
        shapes = [
            ShadeStructure.Shape.PAVILION,
            ShadeStructure.Shape.PERGOLA,
            ShadeStructure.Shape.GAZEBO,
            ShadeStructure.Shape.LOUVERED,
            ShadeStructure.Shape.CUSTOM,
        ]
        for shape in shapes:
            structure = ShadeStructure.objects.create(
                width=ShadeStructure.Width.W10,
                length=ShadeStructure.Length.L12,
                shape=shape,
            )
            self.assertIsNotNone(structure.pk)
            self.assertEqual(structure.shape, shape.value)
    
    def test_width_and_length_choices(self):
        """Test that width and length use the defined choices."""
        # Test a few width choices
        structure = ShadeStructure.objects.create(
            width=ShadeStructure.Width.W6,
            length=ShadeStructure.Length.L36,
            shape=ShadeStructure.Shape.CUSTOM,
        )
        self.assertEqual(structure.width, "6")
        self.assertEqual(structure.length, "36")
    
    def test_kit_without_kit_dimensions(self):
        """Test that kit can be True without specifying kit dimensions."""
        structure = ShadeStructure.objects.create(
            width=ShadeStructure.Width.W12,
            length=ShadeStructure.Length.L16,
            shape=ShadeStructure.Shape.PAVILION,
            kit=True,
        )
        self.assertTrue(structure.kit)
        self.assertIsNone(structure.kit_width)
        self.assertIsNone(structure.kit_length)
    
    def test_kit_with_only_kit_width(self):
        """Test that kit can specify only kit_width."""
        structure = ShadeStructure.objects.create(
            width=ShadeStructure.Width.W12,
            length=ShadeStructure.Length.L16,
            shape=ShadeStructure.Shape.PAVILION,
            kit=True,
            kit_width=ShadeStructure.Width.W10,
        )
        self.assertTrue(structure.kit)
        self.assertEqual(structure.kit_width, "10")
        self.assertIsNone(structure.kit_length)
    
    def test_kit_with_only_kit_length(self):
        """Test that kit can specify only kit_length."""
        structure = ShadeStructure.objects.create(
            width=ShadeStructure.Width.W12,
            length=ShadeStructure.Length.L16,
            shape=ShadeStructure.Shape.PAVILION,
            kit=True,
            kit_length=ShadeStructure.Length.L14,
        )
        self.assertTrue(structure.kit)
        self.assertIsNone(structure.kit_width)
        self.assertEqual(structure.kit_length, "14")

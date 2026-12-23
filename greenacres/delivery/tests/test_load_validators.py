"""Tests for load validation system."""
from decimal import Decimal
from django.test import TestCase
from django.contrib.auth.models import User
from inventory.models import Shed, ShadeStructure, ShedHeightProfile, TruckLoad
from delivery.models import LoadRule
from delivery.validators import (
    ValidationRule,
    ValidationResult,
    MaxLoadLengthRule,
    LoadValidationContext,
    LoadValidator,
    ConfiguredLoadRule,
    item_key,
)


class MaxLoadLengthRuleTest(TestCase):
    """Test the MaxLoadLengthRule validator."""
    
    def setUp(self):
        self.load = TruckLoad.objects.create(year=2026, load_number=1)
    
    def test_load_within_limit(self):
        """Test that loads within 52 feet pass validation."""
        # Create sheds with total length under 52 feet
        shed1 = Shed.objects.create(
            serial="TEST001",
            width="10",
            length="20",
            style=Shed.Style.CLASSIC,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
            status=Shed.Status.ORDERED,
            load=self.load,
        )
        shed2 = Shed.objects.create(
            serial="TEST002",
            width="10",
            length="20",
            style=Shed.Style.CLASSIC,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
            status=Shed.Status.ORDERED,
            load=self.load,
        )
        
        rule = MaxLoadLengthRule()
        result = rule.validate(LoadValidationContext(load=self.load, items=[shed1, shed2]))
        
        # Exact total is 40 feet, so it should pass.
        self.assertIsNone(result)
    
    def test_load_exceeds_limit(self):
        """Test that loads exceeding 52 feet fail validation."""
        # Create sheds that exceed 52 feet total
        shed1 = Shed.objects.create(
            serial="TEST001",
            width="10",
            length="30",
            style=Shed.Style.CLASSIC,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
            status=Shed.Status.ORDERED,
            load=self.load,
        )
        shed2 = Shed.objects.create(
            serial="TEST002",
            width="10",
            length="24",
            style=Shed.Style.CLASSIC,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
            status=Shed.Status.ORDERED,
            load=self.load,
        )
        
        rule = MaxLoadLengthRule()
        result = rule.validate(LoadValidationContext(load=self.load, items=[shed1, shed2]))
        
        # Exact total: 30 + 24 = 54 feet, should fail.
        self.assertIsNotNone(result)
        self.assertFalse(result.passed)
        self.assertEqual(result.severity, "warning")
        self.assertIn("52", result.message)
        self.assertIn("54", result.message)
    
    def test_load_with_ned_uses_exact_length(self):
        """Test that NED flag does not add extra length."""
        shed = Shed.objects.create(
            serial="TEST001",
            width="10",
            length="51",
            style=Shed.Style.CLASSIC,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
            status=Shed.Status.ORDERED,
            load=self.load,
            NED=True,
        )
        
        rule = MaxLoadLengthRule()
        result = rule.validate(LoadValidationContext(load=self.load, items=[shed]))
        
        # Exact total: 51, should pass.
        self.assertIsNone(result)
    
    def test_load_with_kit_dimensions(self):
        """Test that kit dimensions are used when available."""
        # Create a kit shed with different kit dimensions
        from inventory.models import ShedOption
        
        kit_option = ShedOption.objects.create(name="kit", code="SOBOS")
        
        shed = Shed.objects.create(
            serial="TEST001",
            width="12",
            length="32",  # Actual shed dimensions
            kit_length="10",  # Kit is smaller when disassembled
            style=Shed.Style.CLASSIC,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
            status=Shed.Status.ORDERED,
            load=self.load,
        )
        shed.options.add(kit_option)
        
        # Add another regular shed
        shed2 = Shed.objects.create(
            serial="TEST002",
            width="12",
            length="40",
            style=Shed.Style.CLASSIC,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
            status=Shed.Status.ORDERED,
            load=self.load,
        )
        
        rule = MaxLoadLengthRule()
        # Need to prefetch options for is_kit to work properly
        from django.db.models import Prefetch
        sheds = Shed.objects.filter(id__in=[shed.id, shed2.id]).prefetch_related('options')
        
        result = rule.validate(LoadValidationContext(load=self.load, items=list(sheds)))
        
        # Exact total: 10 (kit) + 40 = 50, should pass.
        self.assertIsNone(result)
    
    def test_load_with_shade_structures(self):
        """Test validation with shade structures."""
        structure = ShadeStructure.objects.create(
            serial="SS001",
            width="12",
            length="30",
            structure_style=ShadeStructure.StructureStyle.PAVILION,
            shape=ShadeStructure.Shape.RECTANGLE,
            load=self.load,
        )
        
        shed = Shed.objects.create(
            serial="TEST001",
            width="10",
            length="24",
            style=Shed.Style.CLASSIC,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
            status=Shed.Status.ORDERED,
            load=self.load,
        )
        
        rule = MaxLoadLengthRule()
        result = rule.validate(LoadValidationContext(load=self.load, items=[structure, shed]))
        
        # Exact total: 30 + 24 = 54, should fail.
        self.assertIsNotNone(result)
        self.assertFalse(result.passed)


class LoadValidatorTest(TestCase):
    """Test the LoadValidator service."""
    
    def setUp(self):
        self.load = TruckLoad.objects.create(year=2026, load_number=1)

    def _shed(self, serial, length, load=None, contained_in_shed=None):
        return Shed.objects.create(
            serial=serial,
            width="10",
            length=length,
            style=Shed.Style.CLASSIC,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
            status=Shed.Status.ORDERED,
            load=load or self.load,
            contained_in_shed=contained_in_shed,
        )
    
    def test_validator_with_default_rules(self):
        """Test validator uses seeded configurable rules by default."""
        validator = LoadValidator()
        self.assertEqual(len(validator.rules), 4)
        self.assertTrue(all(isinstance(rule, ConfiguredLoadRule) for rule in validator.rules))
    
    def test_validator_with_custom_rules(self):
        """Test validator with custom rules."""
        custom_rule = MaxLoadLengthRule(max_feet=Decimal("40"))
        validator = LoadValidator(rules=[custom_rule])
        self.assertEqual(len(validator.rules), 1)
    
    def test_validate_passing_load(self):
        """Test validating a load that passes all rules."""
        shed = Shed.objects.create(
            serial="TEST001",
            width="10",
            length="20",
            style=Shed.Style.CLASSIC,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
            status=Shed.Status.ORDERED,
            load=self.load,
        )
        
        validator = LoadValidator()
        failures = validator.validate_load(self.load)
        
        self.assertEqual(len(failures), 0)
        self.assertFalse(validator.has_failures(self.load))
    
    def test_validate_failing_load(self):
        """Test validating a load that fails validation."""
        # Create oversized load
        for i in range(3):
            Shed.objects.create(
                serial=f"TEST{i:03d}",
                width="10",
                length="20",
                style=Shed.Style.CLASSIC,
                siding_color=Shed.Color.WHITE,
                trim_color=Shed.Color.BLACK,
                roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
                status=Shed.Status.ORDERED,
                load=self.load,
            )
        
        validator = LoadValidator()
        failures = validator.validate_load(self.load)
        
        self.assertEqual(len(failures), 1)
        self.assertTrue(validator.has_failures(self.load))
        self.assertIsInstance(failures[0], ValidationResult)

    def test_configured_max_length_uses_shed_count_limit(self):
        rule_model = LoadRule.objects.create(
            name="Count based max length",
            slug="count-based-max-length",
            rule_type=LoadRule.RuleType.MAX_LOAD_LENGTH,
            severity=LoadRule.Severity.HARD_FAIL,
            config={
                "max_feet": "52",
                "max_feet_by_shed_count": {
                    "3": "48",
                    "4": "46",
                    "5": "44",
                },
            },
        )
        sheds = [
            self._shed("COUNT001", "16"),
            self._shed("COUNT002", "16"),
            self._shed("COUNT003", "17"),
        ]

        result = ConfiguredLoadRule(rule_model).validate(
            LoadValidationContext(load=self.load, items=sheds)
        )

        self.assertIsNotNone(result)
        self.assertEqual(result.severity, "hard_fail")
        self.assertIn("48", result.message)
        self.assertIn("49", result.message)

    def test_configured_max_length_falls_back_when_shed_count_missing(self):
        rule_model = LoadRule.objects.create(
            name="Count based max length",
            slug="count-based-max-length",
            rule_type=LoadRule.RuleType.MAX_LOAD_LENGTH,
            severity=LoadRule.Severity.WARNING,
            config={
                "max_feet": "52",
                "max_feet_by_shed_count": {
                    "4": "46",
                    "5": "44",
                },
            },
        )
        sheds = [
            self._shed("FALLBACK001", "16"),
            self._shed("FALLBACK002", "16"),
            self._shed("FALLBACK003", "18"),
        ]

        result = ConfiguredLoadRule(rule_model).validate(
            LoadValidationContext(load=self.load, items=sheds)
        )

        self.assertIsNone(result)

    def test_configured_height_constraint_uses_shed_planning_height(self):
        # A width's own height would win over the all-widths default set here.
        ShedHeightProfile.objects.exclude(width=None).delete()
        ShedHeightProfile.objects.update_or_create(
            style=Shed.Style.CLASSIC,
            width=None,
            defaults={"base_height_ft": Decimal("14.10")},
        )
        rule_model = LoadRule.objects.create(
            name="Height limit",
            slug="height-limit-test",
            rule_type=LoadRule.RuleType.HEIGHT_CONSTRAINT,
            severity=LoadRule.Severity.HARD_FAIL,
            config={"max_height": "14.0"},
        )
        shed = self._shed("HEIGHT001", "10")

        result = ConfiguredLoadRule(rule_model).validate(
            LoadValidationContext(load=self.load, items=[shed])
        )

        self.assertIsNotNone(result)
        self.assertEqual(result.severity, "hard_fail")
        self.assertEqual(result.code, "height_constraint")
        self.assertIn("HEIGHT001", result.message)
        self.assertIn("14.0 feet", result.message)

    def test_height_constraint_can_use_deck_specific_limits(self):
        # A width's own height would win over the all-widths default set here.
        ShedHeightProfile.objects.exclude(width=None).delete()
        ShedHeightProfile.objects.update_or_create(
            style=Shed.Style.CLASSIC,
            width=None,
            defaults={"base_height_ft": Decimal("13.60")},
        )
        rule_model = LoadRule.objects.create(
            name="Deck height limits",
            slug="deck-height-limits-test",
            rule_type=LoadRule.RuleType.HEIGHT_CONSTRAINT,
            severity=LoadRule.Severity.HARD_FAIL,
            config={
                "max_height": "14.0",
                "max_height_by_deck": {"lower": "13.0", "top": "14.0"},
            },
        )
        shed = self._shed("DECKHEIGHT001", "10")
        rule = ConfiguredLoadRule(rule_model)

        lower_result = rule.validate(
            LoadValidationContext(
                load=self.load,
                items=[shed],
                deck_overrides={item_key(shed): "lower"},
            )
        )
        top_result = rule.validate(
            LoadValidationContext(
                load=self.load,
                items=[shed],
                deck_overrides={item_key(shed): "top"},
            )
        )

        self.assertIsNotNone(lower_result)
        self.assertIn("lower deck", lower_result.message)
        self.assertIsNone(top_result)
    
    def test_get_load_items(self):
        """Test getting all items from a load."""
        shed = Shed.objects.create(
            serial="TEST001",
            width="10",
            length="20",
            style=Shed.Style.CLASSIC,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
            status=Shed.Status.ORDERED,
            load=self.load,
        )
        
        structure = ShadeStructure.objects.create(
            serial="SS001",
            width="12",
            length="16",
            structure_style=ShadeStructure.StructureStyle.PAVILION,
            shape=ShadeStructure.Shape.RECTANGLE,
            load=self.load,
        )
        
        validator = LoadValidator()
        items = validator._get_load_items(self.load)
        
        self.assertEqual(len(items), 2)
        self.assertIn(shed, items)
        self.assertIn(structure, items)

    def test_contained_shed_excluded_from_load_items(self):
        """Sheds stored inside another shed should not appear in load items."""
        container_shed = Shed.objects.create(
            serial="CONTAINER001",
            width="12",
            length="20",
            style=Shed.Style.CLASSIC,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
            status=Shed.Status.ORDERED,
            load=self.load,
        )
        contained_shed = Shed.objects.create(
            serial="CONTAINED001",
            width="8",
            length="10",
            style=Shed.Style.CLASSIC,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
            status=Shed.Status.ORDERED,
            load=self.load,
            contained_in_shed=container_shed,
        )

        validator = LoadValidator()
        items = validator._get_load_items(self.load)

        self.assertIn(container_shed, items)
        self.assertNotIn(contained_shed, items)

    def test_contained_shed_not_counted_in_length_validation(self):
        """A shed stored inside another shed must not inflate the total load length."""
        # Container shed: 30 ft. On its own, it is well under 52.
        container_shed = Shed.objects.create(
            serial="CONTAINER002",
            width="12",
            length="30",
            style=Shed.Style.CLASSIC,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
            status=Shed.Status.ORDERED,
            load=self.load,
        )
        # Contained shed: 24 ft. If incorrectly counted, total = 54 ft > 52.
        Shed.objects.create(
            serial="CONTAINED002",
            width="10",
            length="24",
            style=Shed.Style.CLASSIC,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
            status=Shed.Status.ORDERED,
            load=self.load,
            contained_in_shed=container_shed,
        )

        rule = MaxLoadLengthRule()
        result = rule.validate(
            LoadValidationContext(
                load=self.load, items=LoadValidator()._get_load_items(self.load)
            )
        )

        # Only the container counts, so validation must pass.
        self.assertIsNone(result)

    def test_contained_shade_structure_excluded_from_load_items(self):
        """Shade structures stored inside a shed should not appear in load items."""
        container_shed = Shed.objects.create(
            serial="CONTAINER003",
            width="12",
            length="20",
            style=Shed.Style.CLASSIC,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
            status=Shed.Status.ORDERED,
            load=self.load,
        )
        contained_structure = ShadeStructure.objects.create(
            serial="SS_CONTAINED001",
            width="10",
            length="12",
            structure_style=ShadeStructure.StructureStyle.PAVILION,
            shape=ShadeStructure.Shape.RECTANGLE,
            load=self.load,
            contained_in_shed=container_shed,
        )

        validator = LoadValidator()
        items = validator._get_load_items(self.load)

        self.assertIn(container_shed, items)
        self.assertNotIn(contained_structure, items)

    def test_extra_load_item_on_deck_included_in_validation(self):
        """Extra load items on deck should count toward validation length."""
        from inventory.models import ExtraLoadItem

        ExtraLoadItem.objects.create(
            name="Sectional Sofa",
            serial="FURN-001",
            width="8",
            length="30",
            load=self.load,
        )
        Shed.objects.create(
            serial="TESTEXTRA001",
            width="10",
            length="24",
            style=Shed.Style.CLASSIC,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
            status=Shed.Status.ORDERED,
            load=self.load,
        )

        failures = LoadValidator().validate_load(self.load)
        self.assertEqual(len(failures), 1)

    def test_extra_load_item_without_length_is_ignored_in_validation(self):
        """Extra items with unknown length should not break or fail validation."""
        from inventory.models import ExtraLoadItem

        ExtraLoadItem.objects.create(
            name="Unknown Cargo",
            serial="FURN-UNK",
            width="",
            length="",
            load=self.load,
        )

        failures = LoadValidator().validate_load(self.load)
        self.assertEqual(len(failures), 0)

    def test_extra_load_item_contained_in_shed_excluded_from_validation(self):
        """Contained extra load items should not count toward validation length."""
        from inventory.models import ExtraLoadItem

        container = Shed.objects.create(
            serial="CONTAINER004",
            width="10",
            length="24",
            style=Shed.Style.CLASSIC,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
            status=Shed.Status.ORDERED,
            load=self.load,
        )
        item = ExtraLoadItem.objects.create(
            name="Dining Set",
            serial="FURN-002",
            width="8",
            length="40",
            load=self.load,
        )
        item.contained_in_sheds.add(container)

        failures = LoadValidator().validate_load(self.load)
        self.assertEqual(len(failures), 0)

    def test_shed_shipment_part_split_across_two_loads(self):
        """Shipment parts for one shed on two loads should both be counted."""
        from inventory.models import ShedShipmentPart

        other_load = TruckLoad.objects.create(year=2026, load_number=2)
        shed = Shed.objects.create(
            serial="DUBWIDE001",
            width="24",
            length="36",
            style=Shed.Style.DOUBLE_WIDE_GARAGE,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
            status=Shed.Status.ORDERED,
        )

        ShedShipmentPart.objects.create(
            shed=shed,
            part_name="A",
            width="12",
            length="18",
            load=self.load,
        )
        ShedShipmentPart.objects.create(
            shed=shed,
            part_name="B",
            width="12",
            length="18",
            load=other_load,
        )

        self.assertEqual(len(LoadValidator()._get_load_items(self.load)), 1)
        self.assertEqual(len(LoadValidator()._get_load_items(other_load)), 1)

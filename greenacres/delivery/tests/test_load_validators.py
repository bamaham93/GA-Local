"""Tests for load validation system."""
from decimal import Decimal
from django.test import TestCase
from django.contrib.auth.models import User
from inventory.models import Shed, ShadeStructure, TruckLoad
from delivery.validators import (
    ValidationRule,
    ValidationResult,
    MaxLoadLengthRule,
    ShedReadinessRule,
    LoadValidationContext,
    LoadValidator,
    get_shed_readiness_issues,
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
        
        # With margins (0.5 each), total is ~41 feet, should pass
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
        
        # Total: 30 + 0.5 + 24 + 0.5 = 55 feet, should fail
        self.assertIsNotNone(result)
        self.assertFalse(result.passed)
        self.assertEqual(result.severity, "warning")
        self.assertIn("52", result.message)
        self.assertIn("55", result.message)
    
    def test_load_with_ned_margin(self):
        """Test that NED flag adds additional margin."""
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
            NED=True,  # Adds 0.25 extra margin
        )
        
        rule = MaxLoadLengthRule()
        result = rule.validate(LoadValidationContext(load=self.load, items=[shed]))
        
        # Total: 51 + 0.5 + 0.25 = 51.75, should pass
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
        
        # Total: 10 (kit) + 0.5 + 40 + 0.5 = 51, should pass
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
        
        # Total: 30 + 0.5 + 24 + 0.5 = 55, should fail
        self.assertIsNotNone(result)
        self.assertFalse(result.passed)


class LoadValidatorTest(TestCase):
    """Test the LoadValidator service."""
    
    def setUp(self):
        self.load = TruckLoad.objects.create(year=2026, load_number=1)
    
    def test_validator_with_default_rules(self):
        """Test validator uses default rules (MaxLoadLengthRule + ShedReadinessRule)."""
        validator = LoadValidator()
        self.assertEqual(len(validator.rules), 2)
        self.assertIsInstance(validator.rules[0], MaxLoadLengthRule)
        self.assertIsInstance(validator.rules[1], ShedReadinessRule)
    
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
        # Container shed: 30 ft. On its own, 30 + 0.5 = 30.5 ft — well under 52.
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
        # Contained shed: 24 ft. If incorrectly counted, total = 55 ft > 52.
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
        result = rule.validate(LoadValidationContext(load=self.load, items=LoadValidator()._get_load_items(self.load)))

        # Only the container counts (30 + 0.5 = 30.5), so validation must pass.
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


class GetShedReadinessIssuesTest(TestCase):
    """Tests for the get_shed_readiness_issues helper function.

    Uses unsaved Shed instances (``Shed(...)``) to test field checks directly
    without triggering the auto-serial-generation that fires on ``save()``.
    """

    def _shed(self, **kwargs):
        defaults = dict(
            serial="S001",
            width="10",
            length="12",
            style=Shed.Style.CLASSIC,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
            status=Shed.Status.ORDERED,
        )
        defaults.update(kwargs)
        return Shed(**defaults)

    def test_no_issues_for_complete_shed(self):
        shed = self._shed()
        self.assertEqual(get_shed_readiness_issues(shed), [])

    def test_missing_serial_flagged(self):
        shed = self._shed(serial="")
        issues = get_shed_readiness_issues(shed)
        self.assertIn("missing serial number", issues)

    def test_missing_siding_color_flagged(self):
        shed = self._shed(siding_color="")
        issues = get_shed_readiness_issues(shed)
        self.assertIn("missing siding color", issues)

    def test_missing_trim_color_flagged(self):
        shed = self._shed(trim_color="")
        issues = get_shed_readiness_issues(shed)
        self.assertIn("missing trim color", issues)

    def test_missing_roofing_color_flagged(self):
        shed = self._shed(roofing_color="")
        issues = get_shed_readiness_issues(shed)
        self.assertIn("missing roofing color", issues)

    def test_multiple_missing_fields_all_flagged(self):
        shed = self._shed(serial="", siding_color="", roofing_color="")
        issues = get_shed_readiness_issues(shed)
        self.assertIn("missing serial number", issues)
        self.assertIn("missing siding color", issues)
        self.assertIn("missing roofing color", issues)


class ShedReadinessRuleTest(TestCase):
    """Tests for the ShedReadinessRule validator.

    Uses saved Shed instances (``Shed.objects.create()``) to exercise the
    full DB-backed path.  Serials are always provided explicitly here because
    ``Shed.save()`` auto-generates a serial when the field is blank, making
    empty-serial scenarios unreachable for persisted objects.  Those edge cases
    are covered by ``GetShedReadinessIssuesTest`` which uses unsaved instances.
    """

    def setUp(self):
        self.load = TruckLoad.objects.create(year=2026, load_number=10)

    def _shed(self, serial="S001", siding_color="Whi", trim_color="Black",
              roofing_color="CGray"):
        return Shed.objects.create(
            serial=serial,
            width="10",
            length="12",
            style=Shed.Style.CLASSIC,
            siding_color=siding_color,
            trim_color=trim_color,
            roofing_color=roofing_color,
            status=Shed.Status.ORDERED,
            load=self.load,
        )

    def test_passes_when_all_sheds_are_complete(self):
        shed = self._shed()
        rule = ShedReadinessRule()
        result = rule.validate(LoadValidationContext(load=self.load, items=[shed]))
        self.assertIsNone(result)

    def test_fails_when_shed_missing_siding_color(self):
        shed = self._shed(siding_color="")
        rule = ShedReadinessRule()
        result = rule.validate(LoadValidationContext(load=self.load, items=[shed]))
        self.assertIsNotNone(result)
        self.assertFalse(result.passed)
        self.assertEqual(result.code, "shed_readiness")
        self.assertIn("missing siding color", result.message)

    def test_fails_when_shed_missing_color_options(self):
        shed = self._shed(siding_color="", trim_color="")
        rule = ShedReadinessRule()
        result = rule.validate(LoadValidationContext(load=self.load, items=[shed]))
        self.assertIsNotNone(result)
        self.assertFalse(result.passed)
        self.assertIn("missing siding color", result.message)
        self.assertIn("missing trim color", result.message)

    def test_reports_count_of_problem_sheds(self):
        shed1 = self._shed(siding_color="")
        shed2 = self._shed(siding_color="Whi")  # complete — should not count
        shed3 = self._shed(siding_color="")
        rule = ShedReadinessRule()
        result = rule.validate(LoadValidationContext(load=self.load, items=[shed1, shed2, shed3]))
        self.assertIsNotNone(result)
        self.assertIn("2 shed(s)", result.message)

    def test_shade_structure_items_are_skipped(self):
        """ShedReadinessRule should not flag ShadeStructure items."""
        structure = ShadeStructure.objects.create(
            serial="",
            width="12",
            length="16",
            structure_style=ShadeStructure.StructureStyle.PAVILION,
            shape=ShadeStructure.Shape.RECTANGLE,
            load=self.load,
        )
        rule = ShedReadinessRule()
        result = rule.validate(LoadValidationContext(load=self.load, items=[structure]))
        self.assertIsNone(result)

    def test_load_validator_includes_readiness_rule_by_default(self):
        """LoadValidator default rules must include ShedReadinessRule."""
        validator = LoadValidator()
        rule_types = [type(r) for r in validator.rules]
        self.assertIn(ShedReadinessRule, rule_types)

    def test_load_validator_raises_readiness_warning_for_incomplete_shed(self):
        """Full integration: validator should surface readiness issues via validate_load."""
        Shed.objects.create(
            serial="NOSID-INT",
            width="10",
            length="12",
            style=Shed.Style.CLASSIC,
            siding_color="",  # missing siding color
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
            status=Shed.Status.ORDERED,
            load=self.load,
        )
        validator = LoadValidator()
        failures = validator.validate_load(self.load)
        readiness_failures = [f for f in failures if f.code == "shed_readiness"]
        self.assertEqual(len(readiness_failures), 1)
        self.assertIn("missing siding color", readiness_failures[0].message)

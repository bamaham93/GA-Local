from django.forms.models import model_to_dict
from django.test import TestCase

from inventory.config_checker import (
    CombinationConstraintRule,
    ConfigurationChecker,
    DimensionConstraintRule,
    SingleOptionConstraintRule,
    StyleConstraintRule,
    build_configuration_context,
)
from inventory.forms import ShedForm, ShedOptionFormSet
from inventory.models import Shed, ShedOption


class ConfigurationContextTests(TestCase):
    def test_build_configuration_context_normalizes_style_dimensions_and_options(self):
        shed = Shed(style=Shed.Style.DUTCH_BARN, width="12", length="16")
        option = ShedOption(name="Ridge Vent", code="rv")

        context = build_configuration_context(
            object_context=shed,
            selected_options=[{"code": option.code, "name": option.name, "quantity": "2"}],
        )

        self.assertEqual(context.style_code, Shed.Style.DUTCH_BARN)
        self.assertEqual(context.style_name, "Dutch Barn")
        self.assertEqual(context.width, 12)
        self.assertEqual(context.length, 16)
        self.assertEqual(context.quantity_for_any("RIDGE_VENT"), 2)


class ConfigurationRulesTests(TestCase):
    def test_scaffold_rules_emit_expected_violation_codes(self):
        checker = ConfigurationChecker(
            rules=(
                StyleConstraintRule(),
                DimensionConstraintRule(),
                SingleOptionConstraintRule(),
                CombinationConstraintRule(),
            )
        )
        context = build_configuration_context(
            object_context=Shed(style=Shed.Style.MINI_BARN, width="8", length="12"),
            selected_options=[
                {"code": "CUPOLA", "name": "Cupola", "quantity": 1},
                {"code": "DOUBLE_DOOR", "name": "Double Door", "quantity": 1},
                {"code": "RIDGE_VENT", "name": "Ridge Vent", "quantity": 2},
                {"code": "SOLAR_FAN", "name": "Solar Fan", "quantity": 1},
            ],
        )

        violations = checker.check(context)
        self.assertEqual(len(violations), 4)
        self.assertSetEqual(
            {v.code for v in violations},
            {
                "style.cupola_not_allowed",
                "dimension.double_door_requires_width_10",
                "option.ridge_vent_multiple",
                "combination.cupola_solar_fan_conflict",
            },
        )
        # Ridge vent warning should be non-blocking (warning severity)
        ridge_violation = next(v for v in violations if v.code == "option.ridge_vent_multiple")
        self.assertEqual(ridge_violation.severity, "warning")


class ShedFormValidationIntegrationTests(TestCase):
    def _shed_payload(self, **overrides):
        data = {
            "serial": "CFG-001",
            "width": Shed.Width.W8,
            "length": Shed.Length.L12,
            "style": Shed.Style.MINI_BARN,
            "siding_painted": True,
            "siding_color": Shed.Color.WHITE,
            "trim_color": Shed.Color.BLACK,
            "roofing_color": Shed.RoofingColor.DUAL_BLACK,
            "status": Shed.Status.INVENTORY,
        }
        data.update(overrides)
        return data

    def _formset_management_data(self, prefix: str, total_forms: int = 1) -> dict[str, str]:
        return {
            f"{prefix}-TOTAL_FORMS": str(total_forms),
            f"{prefix}-INITIAL_FORMS": "0",
            f"{prefix}-MIN_NUM_FORMS": "0",
            f"{prefix}-MAX_NUM_FORMS": "1000",
        }

    def test_shed_form_clean_uses_checker_for_existing_option_assignments(self):
        cupola = ShedOption.objects.create(name="Cupola", code="CUPOLA")
        shed = Shed.objects.create(**self._shed_payload(serial="CFG-EXISTING"))
        shed.options.add(cupola)

        data = model_to_dict(
            shed,
            fields=[
                "serial",
                "width",
                "length",
                "style",
                "siding_painted",
                "siding_color",
                "trim_color",
                "roofing_color",
                "status",
                "door_location",
            ],
        )
        form = ShedForm(data=data, instance=shed)

        self.assertFalse(form.is_valid())
        self.assertIn("style.cupola_not_allowed", " ".join(form.non_field_errors()))

    def test_option_formset_clean_adds_non_form_errors_and_parent_form_errors(self):
        cupola = ShedOption.objects.create(name="Cupola", code="CUPOLA")
        solar_fan = ShedOption.objects.create(name="Solar Fan", code="SOLAR_FAN")
        parent_form = ShedForm(data=self._shed_payload())
        self.assertTrue(parent_form.is_valid(), parent_form.errors)

        prefix = ShedOptionFormSet(instance=Shed()).prefix
        formset_data = {
            f"{prefix}-0-option": str(cupola.id),
            f"{prefix}-0-quantity": "1",
            f"{prefix}-0-note": "",
            f"{prefix}-1-option": str(solar_fan.id),
            f"{prefix}-1-quantity": "1",
            f"{prefix}-1-note": "",
        }
        formset_data.update(self._formset_management_data(prefix, total_forms=2))

        formset = ShedOptionFormSet(
            data=formset_data,
            instance=Shed(),
            parent_form=parent_form,
        )

        self.assertFalse(formset.is_valid())
        formset_errors = " ".join(formset.non_form_errors())
        parent_errors = " ".join(parent_form.non_field_errors())
        self.assertIn("combination.cupola_solar_fan_conflict", formset_errors)
        self.assertIn("combination.cupola_solar_fan_conflict", parent_errors)

from django.test import TestCase

from inventory.config_validators import (
    ShedConfigurationValidator,
    build_shed_configuration_context,
)
from inventory.models import Shed, ShedOption, ShedOptionAssignment


class ShedConfigurationValidatorTests(TestCase):
    def setUp(self):
        self.shed = Shed.objects.create(
            serial="TESTCFG1",
            width="12",
            length="24",
            style=Shed.Style.CLASSIC,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
            status=Shed.Status.ORDERED,
        )

    def _assign_option(self, code, name=None):
        option = ShedOption.objects.create(name=name or code, code=code)
        ShedOptionAssignment.objects.create(shed=self.shed, option=option, quantity=1)

    def test_valid_configuration_has_no_failures(self):
        self._assign_option("SOTF", "PT Floor")
        context = build_shed_configuration_context(self.shed)

        failures = ShedConfigurationValidator().validate(context)
        self.assertEqual(failures, [])

    def test_conflicting_joist_options_warn(self):
        self._assign_option("SO8OC", "8in Joists")
        self._assign_option("SO12OC", "12in Joists")

        context = build_shed_configuration_context(self.shed)
        failures = ShedConfigurationValidator().validate(context)

        self.assertEqual(len(failures), 1)
        self.assertEqual(failures[0].code, "shed_conflicting_options")

    def test_kit_option_requires_kit_flag(self):
        self._assign_option("SOBOS", "Kit")
        context = build_shed_configuration_context(self.shed)

        failures = ShedConfigurationValidator().validate(context)

        self.assertEqual(len(failures), 1)
        self.assertEqual(failures[0].code, "shed_kit_dimensions_missing")

    def test_kit_flag_requires_kit_dimensions(self):
        self.shed.kit_width = ""
        self.shed.kit_length = ""
        self.shed.save()

        option = ShedOption.objects.create(name="Kit", code="SOBOS")
        self.shed.option_links.create(option=option, quantity=1)

        context = build_shed_configuration_context(self.shed)
        context.is_kit = True
        failures = ShedConfigurationValidator().validate(context)

        self.assertEqual(len(failures), 1)
        self.assertEqual(failures[0].code, "shed_kit_dimensions_missing")

    def test_large_footprint_warns(self):
        self.shed.width = "24"
        self.shed.length = "30"
        self.shed.save()

        context = build_shed_configuration_context(self.shed)
        failures = ShedConfigurationValidator().validate(context)

        self.assertEqual(len(failures), 1)
        self.assertEqual(failures[0].code, "shed_footprint_large")

    def test_style_specific_option_warning(self):
        self.shed.style = Shed.Style.DOUBLE_WIDE_GARAGE
        self.shed.save()
        self._assign_option("SONED3", "3 Deluxe Door")

        context = build_shed_configuration_context(self.shed)
        failures = ShedConfigurationValidator().validate(context)

        self.assertEqual(len(failures), 1)
        self.assertEqual(failures[0].code, "shed_style_option_mismatch")

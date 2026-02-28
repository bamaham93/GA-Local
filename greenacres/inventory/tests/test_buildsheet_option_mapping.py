from unittest.mock import patch

from django.test import TestCase

from inventory.buildsheet_tool import Buildsheet
from inventory.models import Shed, ShedOption, ShedOptionAssignment


class BuildsheetOptionMappingTests(TestCase):
    def create_shed(self, serial: str) -> Shed:
        return Shed.objects.create(
            serial=serial,
            width="10",
            length="16",
            style="M",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status="inv",
        )

    def test_circle_options_from_related_maps_sotf_to_pt_floor(self):
        shed = self.create_shed("LS200001")
        option = ShedOption.objects.create(name="Pressure Treated Floor", code="SOTF")
        ShedOptionAssignment.objects.create(shed=shed, option=option, quantity=1)

        buildsheet = Buildsheet(shed)
        canvas = object()

        with patch.object(Buildsheet, "circle_option", autospec=True) as circle_option:
            buildsheet.circle_options_from_related(canvas)

        circle_option.assert_called_once_with(buildsheet, canvas, "PT Floor")

    def test_circle_options_from_related_maps_sobos_to_kit(self):
        shed = self.create_shed("LS200002")
        option = ShedOption.objects.create(name="Any Kit Name", code="SOBOS")
        ShedOptionAssignment.objects.create(shed=shed, option=option, quantity=1)

        buildsheet = Buildsheet(shed)
        canvas = object()

        with patch.object(Buildsheet, "circle_option", autospec=True) as circle_option:
            buildsheet.circle_options_from_related(canvas)

        circle_option.assert_called_once_with(buildsheet, canvas, "KIT")

    def test_circle_options_from_related_falls_back_to_name_mapping(self):
        shed = self.create_shed("LS200003")
        option = ShedOption.objects.create(name="country dormer", code="UNKNOWN")
        ShedOptionAssignment.objects.create(shed=shed, option=option, quantity=1)

        buildsheet = Buildsheet(shed)
        canvas = object()

        with patch.object(Buildsheet, "circle_option", autospec=True) as circle_option:
            buildsheet.circle_options_from_related(canvas)

        circle_option.assert_called_once_with(buildsheet, canvas, "Country Dormer")

    def test_circle_options_from_related_skips_unmapped_options(self):
        shed = self.create_shed("LS200004")
        option = ShedOption.objects.create(name="Unmapped Option Name", code="UNMAPPED")
        ShedOptionAssignment.objects.create(shed=shed, option=option, quantity=1)

        buildsheet = Buildsheet(shed)
        canvas = object()

        with patch.object(Buildsheet, "circle_option", autospec=True) as circle_option:
            buildsheet.circle_options_from_related(canvas)

        circle_option.assert_not_called()

# inventory/tests/test_buildsheet_colors.py

from django.test import SimpleTestCase, TestCase
from inventory.buildsheet_tool import Buildsheet, color_y_values
from inventory.models import Shed


class BuildsheetColorMappingTests(SimpleTestCase):
    """
    Tests for the T1-11 (painted) buildsheet color mapping.

    Goal:
    - Ensure we don't regress on key mismatches like 'Blue' vs 'wedgewood_blue'.
    - Ensure the painted palette used on this sheet is always mapped.
    """

    def test_color_y_values_keys_match_enum_values(self):
        """
        All keys in color_y_values must correspond to defined Shed.Color values.

        This catches typos like 'wedgewood_blue' that don't exist in the enum.
        """
        enum_values = {c.value for c in Shed.Color}

        for key in color_y_values.keys():
            self.assertIn(
                key,
                enum_values,
                msg=(
                    f"""color_y_values contains key {key!r} which is not a
                    valid Shed.Color value. Did you misspell it or forget
                    to update the enum?"""
                ),
            )

    def test_painted_colors_have_buildsheet_mapping(self):
        """
        The painted T1-11 palette MUST have explicit mappings on this sheet.

        Vinyl-only colors can be handled on a separate buildsheet later,
        but this set represents the colors that should never 500 when
        used on the painted form.
        """
        required_painted_colors = {
            Shed.Color.IRON_ORE,
            Shed.Color.BURNISHED_SLATE,
            Shed.Color.BARN_RED,
            Shed.Color.BROWN,
            Shed.Color.AVOCADO,
            Shed.Color.BUCKSKIN,
            Shed.Color.TURF_GREEN,
            Shed.Color.CLAY,
            Shed.Color.LIGHT_GRAY,
            Shed.Color.SANDSTONE,
            Shed.Color.DAWN_GRAY,
            Shed.Color.NAVAJO_WHITE,
            Shed.Color.BLACK,
            Shed.Color.WHITE,
            Shed.Color.BLUE,  # Wedgewood Blue on the form
        }

        missing = [c for c in required_painted_colors if c.value not in color_y_values]

        self.assertFalse(
            missing,
            msg=(
                "The following painted colors are missing from color_y_values: "
                + ", ".join(f"{c.name} ({c.value})" for c in missing)
            ),
        )

    def test_vinyl_colors_have_buildsheet_mapping(self):
        """
        Vinyl-only colors MUST also have mappings to prevent KeyErrors.

        This ensures that sheds with vinyl siding can generate buildsheets
        without errors, even if the rendered PDF may need refinement later.
        """
        required_vinyl_colors = {
            Shed.Color.BEIGE,
            Shed.Color.KHAKI,
            Shed.Color.ANTIQUE_IVORY,
            Shed.Color.PRAIRIE_WHEAT,
            Shed.Color.CLASSIC_LINEN,
            Shed.Color.SLATE,
            Shed.Color.HERITAGE_GRAY,
            Shed.Color.SLATE_BLUE,
            Shed.Color.SAGE_GREEN,
        }

        missing = [c for c in required_vinyl_colors if c.value not in color_y_values]

        self.assertFalse(
            missing,
            msg=(
                "The following vinyl colors are missing from color_y_values: "
                + ", ".join(f"{c.name} ({c.value})" for c in missing)
            ),
        )

    def test_custom_color_not_in_color_y_values(self):
        """
        The CUSTOM color must NOT be in color_y_values; it is handled by
        skipping the draw call rather than looking up coordinates.
        """
        self.assertNotIn(
            Shed.Color.CUSTOM.value,
            color_y_values,
            msg="CUSTOM should not have a y-value entry; its drawing is intentionally skipped.",
        )


class BuildsheetCustomColorTests(TestCase):
    """Tests that Custom color selections produce no drawing on the buildsheet."""

    def setUp(self):
        self.shed = Shed.objects.create(
            serial="LS000001",
            width="10",
            length="16",
            style="M",
            siding_painted=True,
            siding_color=Shed.Color.CUSTOM,
            trim_color=Shed.Color.CUSTOM,
            roofing_color=Shed.RoofingColor.CUSTOM,
            status="inv",
        )

    def test_buildsheet_generates_without_error_for_custom_colors(self):
        """Buildsheet generation must succeed when all colors are Custom."""
        buildsheet = Buildsheet(self.shed)
        pdf_buffer = buildsheet.generate()
        content = pdf_buffer.read()
        self.assertTrue(content.startswith(b"%PDF"))

    def test_custom_roofing_color_not_circled(self):
        """
        When roofing_color is Custom, circle_option must not be called for it,
        so no KeyError or warning is emitted.
        """
        buildsheet = Buildsheet(self.shed)
        # circle_option returns early without error for unknown keys, but
        # Custom should be skipped entirely before reaching circle_option.
        # We verify by confirming generate() completes and Custom value is
        # absent from option_coords_painted.
        self.assertNotIn(
            Shed.RoofingColor.CUSTOM.value,
            Buildsheet.option_coords_painted,
        )
        pdf_buffer = buildsheet.generate()
        self.assertIsNotNone(pdf_buffer)

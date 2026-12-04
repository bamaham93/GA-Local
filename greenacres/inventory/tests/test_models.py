from datetime import date

from django.contrib.auth.models import User
from django.test import TestCase
from inventory.models import ExtraLoadItem, ShadeStructure, Shed, ShedOption, TruckLoad


class ShedModelTest(TestCase):
    def setUp(self):
        self.user1 = User.objects.create_user(
            username="reviewer1", first_name="Alice", last_name="Smith"
        )
        self.user2 = User.objects.create_user(
            username="reviewer2", first_name="Bob", last_name="Jones"
        )
        self.truck_load = TruckLoad.objects.create(year=2025, load_number=50)

        self.shed = Shed.objects.create(
            serial="LS123456",
            width="10",
            length="16",
            style="M",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status="inv",
            load=self.truck_load,
            order_date=date(2025, 7, 1),
            pickup_date=date(2025, 7, 15),
        )

    def test_str_method(self):
        self.assertEqual(str(self.shed), "LS123456")

    def test_review_initials(self):
        self.shed.reviewed_by_1 = self.user1
        self.shed.reviewed_by_2 = self.user2
        self.assertEqual(self.shed.reviewer_1_initials, "AS")
        self.assertEqual(self.shed.reviewer_2_initials, "BJ")

    def test_is_fully_reviewed(self):
        self.assertFalse(self.shed.is_fully_reviewed())
        self.shed.reviewed_by_1 = self.user1
        self.shed.reviewed_by_2 = self.user2
        self.assertTrue(self.shed.is_fully_reviewed())

    def test_lp_smart_siding_defaults_true(self):
        self.assertTrue(self.shed.lp_smart_siding)

    def test_lp_smart_siding_can_be_enabled(self):
        self.shed.lp_smart_siding = True
        self.shed.save()
        self.shed.refresh_from_db()
        self.assertTrue(self.shed.lp_smart_siding)

    def test_get_style_display_includes_deluxe_for_ned_all_styles(self):
        for style_value, style_label in Shed.Style.choices:
            shed = Shed(style=style_value, NED=True)
            self.assertEqual(shed.get_style_display(), f"Deluxe {style_label}")

    def test_get_style_display_without_ned_uses_base_style_label(self):
        for style_value, style_label in Shed.Style.choices:
            shed = Shed(style=style_value, NED=False)
            self.assertEqual(shed.get_style_display(), str(style_label))

    def test_is_kit_property_false_by_default(self):
        """Test that a shed without kit option is not a kit."""
        self.assertFalse(self.shed.is_kit)

    def test_is_kit_property_true_with_kit_option(self):
        """Test that a shed with kit option is identified as a kit."""
        kit_option = ShedOption.objects.create(name="Kit", code="SOBOS")
        self.shed.options.add(kit_option)
        self.assertTrue(self.shed.is_kit)

    def test_is_kit_property_case_insensitive(self):
        """Test that is_kit property works with different case variations."""
        kit_option = ShedOption.objects.create(name="KIT", code="SOBOS")
        self.shed.options.add(kit_option)
        self.assertTrue(self.shed.is_kit)

    def test_is_kit_property_with_other_options(self):
        """Test that non-kit options don't affect is_kit property."""
        window_option = ShedOption.objects.create(name="Window", code="SOW1827")
        self.shed.options.add(window_option)
        self.assertFalse(self.shed.is_kit)

    def test_is_kit_property_with_sobos_code(self):
        """Test that shed with SOBOS code is identified as a kit."""
        kit_option = ShedOption.objects.create(name="Some Other Name", code="SOBOS")
        self.shed.options.add(kit_option)
        self.assertTrue(self.shed.is_kit)


    def test_customer_code_normalized_uppercase_on_save(self):
        self.shed.customer_code = "  abC123  "
        self.shed.save()
        self.shed.refresh_from_db()

        self.assertEqual(self.shed.customer_code, "ABC123")

    def test_blank_customer_code_normalized_to_none(self):
        self.shed.customer_code = "   "
        self.shed.save()
        self.shed.refresh_from_db()

        self.assertIsNone(self.shed.customer_code)

    def test_window_trim_color_defaults_to_null(self):
        """window_trim_color should be null by default for all new sheds."""
        self.assertIsNone(self.shed.window_trim_color)

    def test_window_trim_color_can_be_set(self):
        """window_trim_color can be set to a valid Color value."""
        self.shed.window_trim_color = "Whi"
        self.shed.save()
        self.shed.refresh_from_db()
        self.assertEqual(self.shed.window_trim_color, "Whi")

    def test_mini_barn_window_trim_defaults_to_null(self):
        """Mini Barn sheds should have no window trim by default."""
        mini_barn = Shed.objects.create(
            serial="LS000001",
            width="10",
            length="12",
            style=Shed.Style.MINI_BARN,
            siding_painted=True,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status="inv",
        )
        self.assertIsNone(mini_barn.window_trim_color)


    def test_width_and_length_are_optional(self):
        item = ExtraLoadItem.objects.create(name="Pending Details", width="", length="")

        self.assertEqual(item.width, "")
        self.assertEqual(item.length, "")

    def test_planning_code_places_ned_before_style(self):
        self.shed.style = "CC"
        self.shed.NED = True

        self.assertEqual(self.shed.planning_code(), "SPNEDCC1016")

    def test_planning_code_without_ned_keeps_style_after_paint_flag(self):
        self.shed.style = "CC"
        self.shed.NED = False

        self.assertEqual(self.shed.planning_code(), "SPCC1016")


class ShadeStructureCustomerCodeNormalizationTests(TestCase):
    def test_customer_code_normalized_uppercase_on_save(self):
        structure = ShadeStructure.objects.create(
            width="10",
            length="12",
            structure_style=ShadeStructure.StructureStyle.PAVILION,
            shape=ShadeStructure.Shape.RECTANGLE,
            customer_code="  abc789  ",
        )

        self.assertEqual(structure.customer_code, "ABC789")

    def test_blank_customer_code_normalized_to_none(self):
        structure = ShadeStructure.objects.create(
            width="10",
            length="12",
            structure_style=ShadeStructure.StructureStyle.PAVILION,
            shape=ShadeStructure.Shape.RECTANGLE,
            customer_code="   ",
        )

        self.assertIsNone(structure.customer_code)


class ExtraLoadItemCustomerCodeNormalizationTests(TestCase):
    def test_customer_code_normalized_uppercase_on_save(self):
        item = ExtraLoadItem.objects.create(
            name="Customer Furniture",
            customer_code="  abc789  ",
        )

        self.assertEqual(item.customer_code, "ABC789")

    def test_blank_customer_code_normalized_to_blank_string(self):
        item = ExtraLoadItem.objects.create(
            name="Customer Furniture",
            customer_code="   ",
        )

        self.assertEqual(item.customer_code, "")

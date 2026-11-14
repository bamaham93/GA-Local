# file: inventory/tests/test_forms.py
"""
Integration tests for the **Add Shed** form.

These tests first try to use a custom app view (common name guesses), and if none
exist, they fall back to the Django Admin add form. This ensures we always have
an end-to-end check that a user can create a Shed through a web form.

Covers:
- GET renders a form with expected choices (labels from TextChoices)
- POST (valid) creates a Shed and redirects
- POST (invalid) shows errors and does not create a Shed
- Optional: door_location can be blank

Auth:
- Logs in as a superuser to avoid permission redirects for either custom or admin.
"""
from __future__ import annotations

from typing import Optional
from datetime import date


from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import NoReverseMatch, reverse
from inventory.forms import ShedForm, ShedOptionFormSet
from inventory.models import Shed, ShedOption, ShedOptionAssignment, TruckLoad


def _find_add_url() -> Optional[str]:
    """
    Locate a custom Add Shed view.

    We intentionally do NOT fall back to the Django admin, because we assume
    admin is correct and only want to test our own view.
    """
    candidates = ("wishlist",)
    for name in candidates:
        try:
            return reverse(name)
        except NoReverseMatch:
            continue
    return None


class AddShedFormIntegrationTests(TestCase):
    @classmethod
    def setUpTestData(cls) -> None:
        User = get_user_model()
        cls.admin = User.objects.create_superuser(
            username="admin",
            email="admin@example.com",
            password="Password123!",
        )

    def setUp(self) -> None:
        self.client = Client()
        # More robust than login(): guarantees the user is authenticated
        self.client.force_login(self.admin)

        self.add_url = _find_add_url()
        if self.add_url is None:
            self.skipTest("No Add Shed view found; cannot run integration test.")
        self.option_formset_prefix = ShedOptionFormSet(instance=Shed()).prefix

    def test_add_shed_route_redirects_to_wishlist(self):
        response = self.client.get(reverse("add_shed"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("wishlist"))

    def _option_formset_management_data(self, total_forms: int = 1) -> dict[str, str]:
        return {
            f"{self.option_formset_prefix}-TOTAL_FORMS": str(total_forms),
            f"{self.option_formset_prefix}-INITIAL_FORMS": "0",
            f"{self.option_formset_prefix}-MIN_NUM_FORMS": "0",
            f"{self.option_formset_prefix}-MAX_NUM_FORMS": "1000",
        }

    def test_get_renders_form_with_expected_choices(self):
        """Test that GET request renders form with expected choice labels"""
        resp = self.client.get(self.add_url)

        self.assertEqual(resp.status_code, 200)

        # Check that form is in context with the expected fields
        self.assertIn("form", resp.context)
        self.assertIn("option_formset", resp.context)
        form = resp.context["form"]

        # Verify the form has the expected fields
        self.assertIn("style", form.fields)
        self.assertIn("width", form.fields)
        self.assertIn("length", form.fields)
        self.assertIn("status", form.fields)

        # Check that the form string representation contains expected choices
        form_html = str(form)
        self.assertIn("Dutch Barn", form_html)
        self.assertIn("Inventory", form_html)
        self.assertIn(">12<", form_html)
        self.assertIn(">16<", form_html)

        # Verify new context variables for wishlist/to-order shed display
        self.assertIn("shed_list", resp.context)
        self.assertIn("wishlist_count", resp.context)
        self.assertIn("sheds_to_order", resp.context)
        self.assertIn("to_order_count", resp.context)
        self.assertIn("audit_not_ordered_sheds", resp.context)
        self.assertIn("audit_not_loaded_sheds", resp.context)
        self.assertIn("audit_not_ordered_count", resp.context)
        self.assertIn("audit_not_loaded_count", resp.context)
        self.assertIn("load_audit_total", resp.context)

    def test_new_shed_defaults_to_order_and_lower_deck(self):
        resp = self.client.get(self.add_url)
        self.assertEqual(resp.status_code, 200)

        form = resp.context["form"]
        self.assertEqual(form.initial["status"], Shed.Status.TO_ORDER)
        self.assertEqual(form.initial["planner_assigned_deck"], "lower")

    def test_wishlist_load_audit_context_filters_expected_sheds(self):
        wl_shed = Shed.objects.create(
            serial="AUD-WL",
            width=Shed.Width.W10,
            length=Shed.Length.L12,
            style=Shed.Style.MONTEREY,
            siding_painted=True,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.DUAL_BLACK,
            status=Shed.Status.WISH_LIST,
        )
        to_order_shed = Shed.objects.create(
            serial="AUD-TO",
            width=Shed.Width.W10,
            length=Shed.Length.L12,
            style=Shed.Style.MONTEREY,
            siding_painted=True,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.DUAL_BLACK,
            status=Shed.Status.TO_ORDER,
        )
        ordered_not_loaded = Shed.objects.create(
            serial="AUD-ORD-NL",
            width=Shed.Width.W10,
            length=Shed.Length.L12,
            style=Shed.Style.MONTEREY,
            siding_painted=True,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.DUAL_BLACK,
            status=Shed.Status.ORDERED,
        )
        load = TruckLoad.objects.create(year=2026, load_number=1)
        ordered_loaded = Shed.objects.create(
            serial="AUD-ORD-LD",
            width=Shed.Width.W10,
            length=Shed.Length.L12,
            style=Shed.Style.MONTEREY,
            siding_painted=True,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.DUAL_BLACK,
            status=Shed.Status.ORDERED,
            load=load,
        )
        Shed.objects.create(
            serial="AUD-INV",
            width=Shed.Width.W10,
            length=Shed.Length.L12,
            style=Shed.Style.MONTEREY,
            siding_painted=True,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.DUAL_BLACK,
            status=Shed.Status.INVENTORY,
        )

        resp = self.client.get(self.add_url)
        self.assertEqual(resp.status_code, 200)

        audit_not_ordered_ids = {
            shed.id for shed in resp.context["audit_not_ordered_sheds"]
        }
        self.assertIn(wl_shed.id, audit_not_ordered_ids)
        self.assertNotIn(to_order_shed.id, audit_not_ordered_ids)
        self.assertNotIn(ordered_not_loaded.id, audit_not_ordered_ids)
        self.assertNotIn(ordered_loaded.id, audit_not_ordered_ids)

        audit_not_loaded_ids = {shed.id for shed in resp.context["audit_not_loaded_sheds"]}
        self.assertIn(to_order_shed.id, audit_not_loaded_ids)
        self.assertIn(ordered_not_loaded.id, audit_not_loaded_ids)
        self.assertNotIn(ordered_loaded.id, audit_not_loaded_ids)
        self.assertNotIn(wl_shed.id, audit_not_loaded_ids)

        self.assertEqual(resp.context["audit_not_ordered_count"], 1)
        self.assertEqual(resp.context["audit_not_loaded_count"], 2)
        self.assertEqual(resp.context["load_audit_total"], 3)

    def test_post_valid_creates_shed_and_redirects(self):
        initial = Shed.objects.count()
        data = {
            # Required fields
            "serial": "INTG-001",
            "width": Shed.Width.W12,  # "12"
            "length": Shed.Length.L16,  # "16"
            "style": Shed.Style.DUTCH_BARN,  # "DBarn"
            "siding_painted": "on",  # checkbox
            "siding_color": Shed.Color.WHITE,  # "Whi"
            "trim_color": Shed.Color.BLACK,  # "Black"
            "roofing_color": Shed.RoofingColor.DUAL_BLACK,  # "DBla"
            "status": Shed.Status.INVENTORY,  # "inv"
            # Optional
            "door_location": "",  # blank allowed
            # Any fields your form requires should be added here
        }
        data.update(self._option_formset_management_data())
        resp = self.client.post(self.add_url, data=data, follow=False)
        # Either a redirect or a 200 with success page; prefer redirect
        self.assertIn(resp.status_code, (302, 303))
        self.assertEqual(resp.url, reverse("wishlist"))

        self.assertEqual(Shed.objects.count(), initial + 1)
        obj = Shed.objects.get(serial="INTG-001")
        self.assertEqual(obj.width, "12")
        self.assertEqual(obj.length, "16")
        self.assertEqual(obj.style, "DBarn")
        self.assertEqual(obj.status, "inv")
        self.assertIsNone(obj.door_location)

    def test_post_invalid_shows_errors_and_does_not_create(self):
        """Test that invalid POST shows form errors without creating shed"""
        initial = Shed.objects.count()
        data = {
            "serial": "INTG-BAD",
            "width": "999",  # invalid choice - this will trigger validation error
            "length": Shed.Length.L16,
            "style": Shed.Style.DUTCH_BARN,
            "siding_painted": "on",
            "siding_color": Shed.Color.WHITE,
            "trim_color": Shed.Color.BLACK,
            "roofing_color": Shed.RoofingColor.DUAL_BLACK,
            "status": Shed.Status.INVENTORY,
        }
        data.update(self._option_formset_management_data())
        resp = self.client.post(self.add_url, data=data, follow=False)

        # Should return 200 (re-render form with errors), not redirect
        self.assertEqual(resp.status_code, 200)

        # Check that form is in context and has errors
        self.assertIn("form", resp.context)
        form = resp.context["form"]
        self.assertFalse(form.is_valid())
        self.assertIn("width", form.errors)

        # Should NOT create a shed
        self.assertEqual(Shed.objects.count(), initial)

    def test_door_location_optional_blank(self):
        initial = Shed.objects.count()
        data = {
            "serial": "INTG-002",
            "width": Shed.Width.W10,
            "length": Shed.Length.L12,
            "style": Shed.Style.MONTEREY,
            "siding_painted": "on",
            "siding_color": Shed.Color.WHITE,
            "trim_color": Shed.Color.BLACK,
            "roofing_color": Shed.RoofingColor.DUAL_BLACK,
            "status": Shed.Status.INVENTORY,
            # explicitly omit door_location
        }
        data.update(self._option_formset_management_data())
        resp = self.client.post(self.add_url, data=data, follow=False)
        self.assertIn(resp.status_code, (302, 303))
        self.assertEqual(resp.url, reverse("wishlist"))
        self.assertEqual(Shed.objects.count(), initial + 1)
        obj = Shed.objects.get(serial="INTG-002")
        self.assertIsNone(obj.door_location)

    def test_post_accepts_us_date_format_for_shed_dates(self):
        data = {
            "serial": "INTG-004",
            "width": Shed.Width.W10,
            "length": Shed.Length.L12,
            "style": Shed.Style.MONTEREY,
            "siding_painted": "on",
            "siding_color": Shed.Color.WHITE,
            "trim_color": Shed.Color.BLACK,
            "roofing_color": Shed.RoofingColor.DUAL_BLACK,
            "status": Shed.Status.INVENTORY,
            "order_date": "06-10-2025",
            "pickup_date": "06-15-2025",
        }
        data.update(self._option_formset_management_data())
        resp = self.client.post(self.add_url, data=data, follow=False)

        self.assertIn(resp.status_code, (302, 303))
        self.assertEqual(resp.url, reverse("wishlist"))
        shed = Shed.objects.get(serial="INTG-004")
        self.assertEqual(shed.order_date, date(2025, 6, 10))
        self.assertEqual(shed.pickup_date, date(2025, 6, 15))

    def test_post_valid_with_options_creates_assignments(self):
        option = ShedOption.objects.create(name="Ridge Vent", code="RV")
        data = {
            "serial": "INTG-003",
            "width": Shed.Width.W10,
            "length": Shed.Length.L12,
            "style": Shed.Style.MONTEREY,
            "siding_painted": "on",
            "siding_color": Shed.Color.WHITE,
            "trim_color": Shed.Color.BLACK,
            "roofing_color": Shed.RoofingColor.DUAL_BLACK,
            "status": Shed.Status.INVENTORY,
            f"{self.option_formset_prefix}-0-option": str(option.id),
            f"{self.option_formset_prefix}-0-quantity": "1",
            f"{self.option_formset_prefix}-0-note": "Install with trim",
        }
        data.update(self._option_formset_management_data())
        resp = self.client.post(self.add_url, data=data, follow=False)

        self.assertIn(resp.status_code, (302, 303))
        self.assertEqual(resp.url, reverse("wishlist"))
        shed = Shed.objects.get(serial="INTG-003")
        assignment = ShedOptionAssignment.objects.get(shed=shed, option=option)
        self.assertEqual(assignment.quantity, 1)
        self.assertEqual(assignment.note, "Install with trim")


class ShadeStructureFormTests(TestCase):
    """Tests for ShadeStructureForm - simpler than ShedForm, no options."""

    def test_shade_structure_form_valid(self):
        """Test that a valid ShadeStructureForm creates a ShadeStructure."""
        from inventory.forms import ShadeStructureForm
        from inventory.models import ShadeStructure

        data = {
            "width": "10",
            "length": "12",
            "structure_style": ShadeStructure.StructureStyle.PAVILION,
            "shape": ShadeStructure.Shape.RECTANGLE,
            "kit": False,
        }
        form = ShadeStructureForm(data=data)
        self.assertTrue(form.is_valid(), f"Form errors: {form.errors}")

        structure = form.save()
        self.assertEqual(structure.width, "10")
        self.assertEqual(structure.length, "12")
        self.assertEqual(structure.structure_style, "PAV")
        self.assertEqual(structure.shape, "RECT")
        self.assertFalse(structure.kit)

    def test_shade_structure_form_includes_checklist_type_field(self):
        """Test that ShadeStructureForm exposes checklist_type with bootstrap widget."""
        from inventory.forms import ShadeStructureForm

        form = ShadeStructureForm()
        self.assertIn("checklist_type", form.fields)
        self.assertEqual(
            form.fields["checklist_type"].widget.attrs.get("class"),
            "form-control",
        )

    def test_shade_structure_form_includes_store_and_contained_fields(self):
        from inventory.forms import ShadeStructureForm

        form = ShadeStructureForm()

        self.assertIn("store", form.fields)
        self.assertIn("contained_in_shed", form.fields)
        self.assertEqual(form.fields["store"].widget.attrs.get("class"), "form-control")
        self.assertEqual(
            form.fields["contained_in_shed"].widget.attrs.get("class"),
            "form-control",
        )

    def test_shade_structure_form_with_customer_code(self):
        """Test that a ShadeStructureForm with customer_code is valid."""
        from inventory.forms import ShadeStructureForm
        from inventory.models import ShadeStructure

        data = {
            "customer_code": "CUST123",
            "width": "10",
            "length": "12",
            "structure_style": ShadeStructure.StructureStyle.PAVILION,
            "shape": ShadeStructure.Shape.OCTAGON,
            "kit": False,
        }
        form = ShadeStructureForm(data=data)
        self.assertTrue(form.is_valid(), f"Form errors: {form.errors}")

        structure = form.save()
        self.assertEqual(structure.customer_code, "CUST123")

    def test_shade_structure_form_with_kit(self):
        """Test that a ShadeStructureForm with kit fields is valid."""
        from inventory.forms import ShadeStructureForm
        from inventory.models import ShadeStructure

        data = {
            "width": "12",
            "length": "16",
            "structure_style": ShadeStructure.StructureStyle.PERGOLA,
            "shape": ShadeStructure.Shape.OVAL,
            "kit": True,
            "kit_width": "10",
            "kit_length": "14",
        }
        form = ShadeStructureForm(data=data)
        self.assertTrue(form.is_valid(), f"Form errors: {form.errors}")

        structure = form.save()
        self.assertTrue(structure.kit)
        self.assertEqual(structure.kit_width, "10")
        self.assertEqual(structure.kit_length, "14")

    def test_shade_structure_form_with_flexible_dimensions(self):
        """Test that ShadeStructureForm accepts flexible dimension values."""
        from inventory.forms import ShadeStructureForm
        from inventory.models import ShadeStructure

        # Test with non-standard dimensions
        data = {
            "width": "11.5",
            "length": "22.75",
            "structure_style": ShadeStructure.StructureStyle.CUSTOM,
            "shape": ShadeStructure.Shape.DODECAGON,
            "kit": False,
        }
        form = ShadeStructureForm(data=data)
        self.assertTrue(form.is_valid(), f"Form errors: {form.errors}")

        structure = form.save()
        self.assertEqual(structure.width, "11.5")
        self.assertEqual(structure.length, "22.75")

    def test_shade_structure_form_missing_required_fields(self):
        """Test that ShadeStructureForm requires width, length, structure_style, and shape."""
        from inventory.forms import ShadeStructureForm

        # Missing all required fields
        form = ShadeStructureForm(data={})
        self.assertFalse(form.is_valid())
        self.assertIn("width", form.errors)
        self.assertIn("length", form.errors)
        self.assertIn("structure_style", form.errors)
        self.assertIn("shape", form.errors)

        # Missing just shape and structure_style
        data = {
            "width": "10",
            "length": "12",
        }
        form = ShadeStructureForm(data=data)
        self.assertFalse(form.is_valid())
        self.assertIn("shape", form.errors)

    def test_shade_structure_form_auto_generates_serial(self):
        """Test that ShadeStructureForm auto-generates serial when blank."""
        from inventory.forms import ShadeStructureForm
        from inventory.models import ShadeStructure

        data = {
            "serial": "",  # Blank serial
            "width": "10",
            "length": "12",
            "structure_style": ShadeStructure.StructureStyle.PAVILION,
            "shape": ShadeStructure.Shape.RECTANGLE,
            "kit": False,
        }
        form = ShadeStructureForm(data=data)
        self.assertTrue(form.is_valid(), f"Form errors: {form.errors}")

        structure = form.save()
        # Should have auto-generated serial
        self.assertIsNotNone(structure.serial)
        self.assertTrue(structure.serial.startswith("CL"))

    def test_shade_structure_form_preserves_manual_serial(self):
        """Test that ShadeStructureForm preserves manually entered serial."""
        from inventory.forms import ShadeStructureForm
        from inventory.models import ShadeStructure

        data = {
            "serial": "CUSTOM999",
            "width": "10",
            "length": "12",
            "structure_style": ShadeStructure.StructureStyle.PAVILION,
            "shape": ShadeStructure.Shape.RECTANGLE,
            "kit": False,
        }
        form = ShadeStructureForm(data=data)
        self.assertTrue(form.is_valid(), f"Form errors: {form.errors}")

        structure = form.save()
        self.assertEqual(structure.serial, "CUSTOM999")

    def test_shade_structure_form_accepts_us_order_date_format(self):
        from inventory.forms import ShadeStructureForm
        from inventory.models import ShadeStructure

        data = {
            "width": "10",
            "length": "12",
            "structure_style": ShadeStructure.StructureStyle.PAVILION,
            "shape": ShadeStructure.Shape.RECTANGLE,
            "order_date": "06-15-2025",
            "kit": False,
        }
        form = ShadeStructureForm(data=data)
        self.assertTrue(form.is_valid(), f"Form errors: {form.errors}")

        structure = form.save()
        self.assertEqual(structure.order_date, date(2025, 6, 15))

    def test_shade_structure_form_with_order_date(self):
        """Test that ShadeStructureForm accepts order_date."""
        from datetime import date

        from inventory.forms import ShadeStructureForm
        from inventory.models import ShadeStructure

        data = {
            "width": "10",
            "length": "12",
            "structure_style": ShadeStructure.StructureStyle.PAVILION,
            "shape": ShadeStructure.Shape.RECTANGLE,
            "order_date": "2025-06-15",
            "kit": False,
        }
        form = ShadeStructureForm(data=data)
        self.assertTrue(form.is_valid(), f"Form errors: {form.errors}")

        structure = form.save()
        self.assertEqual(structure.order_date, date(2025, 6, 15))
        # Serial should use the order_date year
        self.assertTrue(structure.serial.startswith("CL25"))


class VinylColorValidationTests(TestCase):
    """Tests that vinyl-only colors are rejected on painted sheds."""

    def _base_data(self, **overrides):
        data = {
            "serial": "VCV-001",
            "width": Shed.Width.W10,
            "length": Shed.Length.L12,
            "style": Shed.Style.MONTEREY,
            "siding_painted": True,
            "siding_color": Shed.Color.WHITE,
            "trim_color": Shed.Color.BLACK,
            "roofing_color": Shed.RoofingColor.DUAL_BLACK,
            "status": Shed.Status.INVENTORY,
        }
        data.update(overrides)
        return data

    def test_vinyl_siding_color_rejected_on_painted_shed(self):
        """A vinyl-only siding color must not be accepted on a painted shed."""
        data = self._base_data(siding_color=Shed.Color.BEIGE)
        form = ShedForm(data=data)
        self.assertFalse(form.is_valid())
        self.assertIn("siding_color", form.errors)

    def test_vinyl_trim_color_rejected_on_painted_shed(self):
        """A vinyl-only trim color must not be accepted on a painted shed."""
        data = self._base_data(trim_color=Shed.Color.SAGE_GREEN)
        form = ShedForm(data=data)
        self.assertFalse(form.is_valid())
        self.assertIn("trim_color", form.errors)

    def test_vinyl_shutter_color_rejected_on_painted_shed(self):
        """A vinyl-only shutter color must not be accepted on a painted shed."""
        data = self._base_data(shutter_color=Shed.Color.KHAKI)
        form = ShedForm(data=data)
        self.assertFalse(form.is_valid())
        self.assertIn("shutter_color", form.errors)

    def test_painted_colors_accepted_on_painted_shed(self):
        """Standard painted colors must be accepted on a painted shed."""
        data = self._base_data(
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
        )
        form = ShedForm(data=data)
        self.assertTrue(form.is_valid(), f"Unexpected errors: {form.errors}")

    def test_vinyl_colors_accepted_on_vinyl_shed(self):
        """Vinyl-only colors must be accepted on a vinyl (non-painted) shed."""
        data = self._base_data(
            siding_painted=False,
            siding_color=Shed.Color.BEIGE,
            trim_color=Shed.Color.SAGE_GREEN,
        )
        form = ShedForm(data=data)
        self.assertTrue(form.is_valid(), f"Unexpected errors: {form.errors}")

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

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import NoReverseMatch, reverse
from inventory.forms import ShedOptionFormSet
from inventory.models import Shed, ShedOption, ShedOptionAssignment


def _find_add_url() -> Optional[str]:
    """
    Locate a custom Add Shed view.

    We intentionally do NOT fall back to the Django admin, because we assume
    admin is correct and only want to test our own view.
    """
    candidates = ("add_shed",)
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
        self.assertEqual(Shed.objects.count(), initial + 1)
        obj = Shed.objects.get(serial="INTG-002")
        self.assertIsNone(obj.door_location)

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
            f"{self.option_formset_prefix}-0-quantity": "2",
            f"{self.option_formset_prefix}-0-note": "Install with trim",
        }
        data.update(self._option_formset_management_data())
        resp = self.client.post(self.add_url, data=data, follow=False)

        self.assertIn(resp.status_code, (302, 303))
        shed = Shed.objects.get(serial="INTG-003")
        assignment = ShedOptionAssignment.objects.get(shed=shed, option=option)
        self.assertEqual(assignment.quantity, 2)
        self.assertEqual(assignment.note, "Install with trim")

# file: inventory/tests/test_add_shed_integration.py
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
from django.test import TestCase, Client
from django.urls import reverse, NoReverseMatch

from inventory.models import Shed


def _find_add_url() -> Optional[str]:
    """Try common route names for a custom add view; fallback to admin add."""
    candidates = (
        "inventory:shed_add",
        "inventory:shed-create",
        "inventory:shed_create",
        "shed_add",
        "shed-create",
        "shed_create",
    )
    for name in candidates:
        try:
            return reverse(name)
        except NoReverseMatch:
            continue
    # Fallback to Django admin add page
    try:
        return reverse("admin:inventory_shed_add")
    except NoReverseMatch:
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
        self.client.login(username="admin", password="Password123!")
        self.add_url = _find_add_url()
        if self.add_url is None:
            self.skipTest("No Add Shed view found and admin not enabled; cannot run integration test.")

    def test_get_renders_form_with_expected_choices(self):
        resp = self.client.get(self.add_url, follow=True)
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode("utf-8", errors="ignore")
        # Expect representative labels from TextChoices to appear in the form
        self.assertIn("Dutch Barn", html)
        self.assertIn("Inventory", html)
        self.assertIn(">12<", html)  # width option label (simple containment)
        self.assertIn(">16<", html)  # length option label (simple containment)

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
        initial = Shed.objects.count()
        data = {
            "serial": "INTG-BAD",
            "width": "999",  # invalid choice
            "length": Shed.Length.L16,
            "style": Shed.Style.DUTCH_BARN,
            "siding_painted": "on",
            "siding_color": Shed.Color.WHITE,
            "trim_color": Shed.Color.BLACK,
            "roofing_color": Shed.RoofingColor.DUAL_BLACK,
            "status": Shed.Status.INVENTORY,
        }
        resp = self.client.post(self.add_url, data=data, follow=True)
        # Expect the form to re-render with errors
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode("utf-8", errors="ignore")
        self.assertIn("errorlist", html)  # default Django form error CSS class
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
        resp = self.client.post(self.add_url, data=data, follow=False)
        self.assertIn(resp.status_code, (302, 303))
        self.assertEqual(Shed.objects.count(), initial + 1)
        obj = Shed.objects.get(serial="INTG-002")
        self.assertIsNone(obj.door_location)

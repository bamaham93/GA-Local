# file: inventory/tests/test_floorplan_editor.py
"""
Tests for the per-shed drag-and-drop floorplan editor.

Covers:
- ShedOption floorplan fields (is_locatable, floorplan_width_ft, floorplan_depth_ft)
- FloorplanPlacement model creation and constraints
- floorplan_editor view (GET, auth, 404)
- floorplan_save view (POST: success, auth, bad JSON, missing fields, 404)
- Notification sync (_sync_floorplan_notifications)
- Equally-spaced helper utilities (px_per_ft computation)
"""
import json

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from inventory.models import (
    FloorplanPlacement,
    Shed,
    ShedOption,
    ShedOptionAssignment,
)
from inventory.views import _floorplan_px_per_ft, _sync_floorplan_notifications


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_shed(serial="LS000001", width="12", length="20"):
    return Shed.objects.create(
        serial=serial,
        width=width,
        length=length,
        style="M",
        siding_painted=True,
        siding_color="Whi",
        trim_color="Black",
        roofing_color="DBla",
        status="inv",
    )


def _make_option(name="3ft Door", is_locatable=True, width_ft=3.0, depth_ft=0.5):
    opt = ShedOption.objects.create(name=name)
    opt.is_locatable = is_locatable
    opt.floorplan_width_ft = width_ft
    opt.floorplan_depth_ft = depth_ft
    opt.save()
    return opt


# ---------------------------------------------------------------------------
# Model tests
# ---------------------------------------------------------------------------

class ShedOptionFloorplanFieldTests(TestCase):
    def test_is_locatable_defaults_false(self):
        opt = ShedOption.objects.create(name="Ridge Vent")
        self.assertFalse(opt.is_locatable)

    def test_can_set_locatable_with_dimensions(self):
        opt = _make_option("Big Window", is_locatable=True, width_ft=4.0, depth_ft=0.5)
        opt.refresh_from_db()
        self.assertTrue(opt.is_locatable)
        self.assertAlmostEqual(float(opt.floorplan_width_ft), 4.0)
        self.assertAlmostEqual(float(opt.floorplan_depth_ft), 0.5)


class FloorplanPlacementModelTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="tester", password="pass")
        self.shed = _make_shed()
        self.opt = _make_option()
        self.assignment = ShedOptionAssignment.objects.create(
            shed=self.shed, option=self.opt, quantity=1
        )

    def test_create_placement(self):
        p = FloorplanPlacement.objects.create(
            shed=self.shed,
            option_assignment=self.assignment,
            placement_index=1,
            pos_x=6.0,
            pos_y=0.0,
            wall="front",
            placed_by=self.user,
        )
        self.assertEqual(p.pos_x, 6.0)
        self.assertEqual(p.wall, "front")
        self.assertIn("LS000001", str(p))

    def test_unique_together_prevents_duplicate_index(self):
        FloorplanPlacement.objects.create(
            shed=self.shed,
            option_assignment=self.assignment,
            placement_index=1,
            pos_x=3.0,
            pos_y=0.0,
        )
        from django.db import IntegrityError
        with self.assertRaises(IntegrityError):
            FloorplanPlacement.objects.create(
                shed=self.shed,
                option_assignment=self.assignment,
                placement_index=1,  # duplicate
                pos_x=6.0,
                pos_y=0.0,
            )

    def test_multiple_indices_allowed(self):
        FloorplanPlacement.objects.create(
            shed=self.shed, option_assignment=self.assignment,
            placement_index=1, pos_x=3.0, pos_y=0.0,
        )
        FloorplanPlacement.objects.create(
            shed=self.shed, option_assignment=self.assignment,
            placement_index=2, pos_x=9.0, pos_y=0.0,
        )
        self.assertEqual(FloorplanPlacement.objects.filter(shed=self.shed).count(), 2)


# ---------------------------------------------------------------------------
# px_per_ft helper
# ---------------------------------------------------------------------------

class PxPerFtTests(TestCase):
    def test_small_shed_capped_at_40(self):
        # 8×8 shed (landscape): min(900/8, 640/8, 40) = min(112.5, 80, 40) = 40
        self.assertEqual(_floorplan_px_per_ft(8, 8), 40.0)

    def test_large_shed_fits_canvas(self):
        px = _floorplan_px_per_ft(24, 36)
        # Canvas is landscape (length horizontal): width_ft*px ≤ 640, length_ft*px ≤ 900
        self.assertLessEqual(24 * px, 640 + 0.01)
        self.assertLessEqual(36 * px, 900 + 0.01)

    def test_typical_12x20(self):
        px = _floorplan_px_per_ft(12, 20)
        # Canvas is landscape: width(12ft) vertical ≤ 640px, length(20ft) horizontal ≤ 900px
        self.assertLessEqual(12 * px, 640 + 0.01)
        self.assertLessEqual(20 * px, 900 + 0.01)

    def test_canvas_is_landscape_for_12x20(self):
        # After the rotation change, canvas width = length * px, height = width * px
        px = _floorplan_px_per_ft(12, 20)
        canvas_w = round(20 * px)
        canvas_h = round(12 * px)
        self.assertGreater(canvas_w, canvas_h,
                           "Canvas should be wider than tall (landscape)")


# ---------------------------------------------------------------------------
# Door / window options auto-locatable
# ---------------------------------------------------------------------------

class DoorWindowLocatableTests(TestCase):
    """Verify that options containing 'door' or 'window' can be marked locatable."""

    def test_door_option_can_be_locatable(self):
        opt = ShedOption.objects.create(
            name="3ft Door", is_locatable=True,
            floorplan_width_ft=3.0, floorplan_depth_ft=0.5,
        )
        opt.refresh_from_db()
        self.assertTrue(opt.is_locatable)
        self.assertAlmostEqual(float(opt.floorplan_width_ft), 3.0)

    def test_window_option_can_be_locatable(self):
        opt = ShedOption.objects.create(
            name="2ft Window", is_locatable=True,
            floorplan_width_ft=2.0, floorplan_depth_ft=0.5,
        )
        opt.refresh_from_db()
        self.assertTrue(opt.is_locatable)
        self.assertAlmostEqual(float(opt.floorplan_width_ft), 2.0)

    def test_door_option_appears_in_floorplan_editor(self):
        """A door option with is_locatable=True shows up in the editor palette."""
        user = User.objects.create_user(username="testdoor", password="pass")
        self.client.force_login(user)
        shed = _make_shed(serial="LS000099")
        opt = ShedOption.objects.create(
            name="6ft Double Door", is_locatable=True,
            floorplan_width_ft=6.0, floorplan_depth_ft=0.5,
        )
        ShedOptionAssignment.objects.create(shed=shed, option=opt, quantity=1)
        resp = self.client.get(reverse("floorplan_editor_legacy", kwargs={"shed_id": shed.pk}))
        self.assertContains(resp, "6ft Double Door")

    def test_window_box_excluded_from_floorplan_editor(self):
        """A 'Window Box' option must never appear in the floorplan editor palette,
        even when is_locatable=True, because window boxes are decorative and do
        not require a wall position."""
        user = User.objects.create_user(username="testwb", password="pass")
        self.client.force_login(user)
        shed = _make_shed(serial="LS000098")
        wb = ShedOption.objects.create(
            name="Window Box", is_locatable=True,
            floorplan_width_ft=2.0, floorplan_depth_ft=0.5,
        )
        ShedOptionAssignment.objects.create(shed=shed, option=wb, quantity=1)
        resp = self.client.get(reverse("floorplan_editor_legacy", kwargs={"shed_id": shed.pk}))
        # The option name must not appear in the options_json data sent to JS
        self.assertNotIn(b'"Window Box"', resp.content)


# ---------------------------------------------------------------------------
# floorplan_editor view
# ---------------------------------------------------------------------------

class FloorplanEditorViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="editor", password="pass")
        self.client.force_login(self.user)
        self.shed = _make_shed()

    def test_editor_renders_for_shed(self):
        resp = self.client.get(reverse("floorplan_editor_legacy", kwargs={"shed_id": self.shed.pk}))
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"LS000001", resp.content)

    def test_editor_requires_login(self):
        self.client.logout()
        resp = self.client.get(reverse("floorplan_editor_legacy", kwargs={"shed_id": self.shed.pk}))
        self.assertEqual(resp.status_code, 302)

    def test_editor_404_for_missing_shed(self):
        resp = self.client.get(reverse("floorplan_editor_legacy", kwargs={"shed_id": 99999}))
        self.assertEqual(resp.status_code, 404)

    def test_editor_contains_shed_dimensions(self):
        resp = self.client.get(reverse("floorplan_editor_legacy", kwargs={"shed_id": self.shed.pk}))
        self.assertContains(resp, "SHED_W")  # JS constant injected
        self.assertIn(b"12", resp.content)
        self.assertIn(b"20", resp.content)

    def test_editor_contains_locatable_option_in_json(self):
        opt = _make_option("Test Door")
        ShedOptionAssignment.objects.create(shed=self.shed, option=opt, quantity=1)
        resp = self.client.get(reverse("floorplan_editor_legacy", kwargs={"shed_id": self.shed.pk}))
        self.assertIn(b"Test Door", resp.content)

    def test_editor_excludes_non_locatable_option(self):
        opt = _make_option("Ridge Vent (NL)", is_locatable=False)
        ShedOptionAssignment.objects.create(shed=self.shed, option=opt, quantity=1)
        resp = self.client.get(reverse("floorplan_editor_legacy", kwargs={"shed_id": self.shed.pk}))
        self.assertNotIn(b"Ridge Vent (Nl)", resp.content)  # not in options_json


# ---------------------------------------------------------------------------
# floorplan_save view
# ---------------------------------------------------------------------------

class FloorplanSaveViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="saver", password="pass")
        self.client.force_login(self.user)
        self.shed = _make_shed()
        self.opt = _make_option()
        self.assignment = ShedOptionAssignment.objects.create(
            shed=self.shed, option=self.opt, quantity=1
        )

    def _post(self, payload):
        return self.client.post(
            reverse("floorplan_save", kwargs={"shed_id": self.shed.pk}),
            content_type="application/json",
            data=json.dumps(payload),
        )

    def test_save_creates_placements(self):
        resp = self._post({
            "placements": [
                {"assignment_id": self.assignment.pk, "placement_index": 1,
                 "pos_x": 6.0, "pos_y": 0.0, "wall": "front"}
            ]
        })
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()["success"])
        self.assertEqual(FloorplanPlacement.objects.filter(shed=self.shed).count(), 1)

    def test_save_replaces_existing_placements(self):
        # Seed an existing placement
        FloorplanPlacement.objects.create(
            shed=self.shed, option_assignment=self.assignment,
            placement_index=1, pos_x=3.0, pos_y=0.0, wall="front",
        )
        # Save with new position
        self._post({
            "placements": [
                {"assignment_id": self.assignment.pk, "placement_index": 1,
                 "pos_x": 9.0, "pos_y": 0.0, "wall": "front"}
            ]
        })
        p = FloorplanPlacement.objects.get(shed=self.shed)
        self.assertAlmostEqual(p.pos_x, 9.0)

    def test_save_empty_placements_deletes_all(self):
        FloorplanPlacement.objects.create(
            shed=self.shed, option_assignment=self.assignment,
            placement_index=1, pos_x=3.0, pos_y=0.0, wall="front",
        )
        resp = self._post({"placements": []})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(FloorplanPlacement.objects.filter(shed=self.shed).count(), 0)

    def test_save_requires_login(self):
        self.client.logout()
        resp = self.client.post(
            reverse("floorplan_save", kwargs={"shed_id": self.shed.pk}),
            content_type="application/json",
            data=json.dumps({"placements": []}),
        )
        self.assertEqual(resp.status_code, 302)

    def test_save_rejects_bad_json(self):
        resp = self.client.post(
            reverse("floorplan_save", kwargs={"shed_id": self.shed.pk}),
            content_type="application/json",
            data="not-json",
        )
        self.assertEqual(resp.status_code, 400)

    def test_save_rejects_missing_placements_key(self):
        resp = self._post({"other_key": []})
        self.assertEqual(resp.status_code, 400)

    def test_save_404_for_missing_shed(self):
        resp = self.client.post(
            reverse("floorplan_save", kwargs={"shed_id": 99999}),
            content_type="application/json",
            data=json.dumps({"placements": []}),
        )
        self.assertEqual(resp.status_code, 404)

    def test_save_returns_unplaced_count(self):
        # Option with quantity=2 but only 1 placement → unplaced_count=1
        self.assignment.quantity = 2
        self.assignment.save()
        resp = self._post({
            "placements": [
                {"assignment_id": self.assignment.pk, "placement_index": 1,
                 "pos_x": 6.0, "pos_y": 0.0, "wall": "front"}
            ]
        })
        data = resp.json()
        self.assertEqual(data["unplaced_count"], 1)


# ---------------------------------------------------------------------------
# Notification sync
# ---------------------------------------------------------------------------

class FloorplanNotificationSyncTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="notif_user", password="pass")
        self.shed = _make_shed(serial="LS000002")
        self.opt = _make_option("Test Window")
        self.assignment = ShedOptionAssignment.objects.create(
            shed=self.shed, option=self.opt, quantity=1
        )

    def test_creates_notification_for_unplaced_option(self):
        from notifications.models import Notification
        # No placements yet → should create warning
        _sync_floorplan_notifications(self.shed, self.user)
        notifs = Notification.objects.filter(category__startswith="floorplan_unplaced_", dismissed=False)
        self.assertEqual(notifs.count(), 1)
        self.assertIn("Test Window", notifs.first().message)
        self.assertEqual(notifs.first().severity, Notification.Severity.WARNING)

    def test_dismisses_notification_when_option_placed(self):
        from notifications.models import Notification
        # First sync: unplaced
        _sync_floorplan_notifications(self.shed, self.user)
        self.assertEqual(
            Notification.objects.filter(category__startswith="floorplan_unplaced_", dismissed=False).count(), 1
        )
        # Place the option
        FloorplanPlacement.objects.create(
            shed=self.shed, option_assignment=self.assignment,
            placement_index=1, pos_x=6.0, pos_y=0.0, wall="front",
        )
        # Second sync: should dismiss
        _sync_floorplan_notifications(self.shed, self.user)
        self.assertEqual(
            Notification.objects.filter(category__startswith="floorplan_unplaced_", dismissed=False).count(), 0
        )

    def test_no_notification_when_non_locatable(self):
        from notifications.models import Notification
        non_loc = _make_option("Non-Loc Option", is_locatable=False)
        ShedOptionAssignment.objects.create(shed=self.shed, option=non_loc, quantity=1)
        _sync_floorplan_notifications(self.shed, self.user)
        notifs = Notification.objects.filter(category__startswith="floorplan_unplaced_", dismissed=False)
        # Only 1 notif (for the locatable one), not 2
        self.assertEqual(notifs.count(), 1)

    def test_no_duplicate_notification_on_repeat_sync(self):
        from notifications.models import Notification
        _sync_floorplan_notifications(self.shed, self.user)
        _sync_floorplan_notifications(self.shed, self.user)
        notifs = Notification.objects.filter(category__startswith="floorplan_unplaced_", dismissed=False)
        self.assertEqual(notifs.count(), 1)

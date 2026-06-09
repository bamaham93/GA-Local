"""
Tests for the lot app: models, views, and forms.
"""

from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse
from inventory.models import Shed
from lot.models import LotMoveTask, LotZone


def make_shed(**kwargs):
    defaults = {
        "serial": "LS264001",
        "width": "10",
        "length": "12",
        "style": "CC",
        "siding_color": "whi",
        "trim_color": "whi",
        "roofing_color": "BlaArc",
        "status": Shed.Status.INVENTORY,
    }
    defaults.update(kwargs)
    return Shed.objects.create(**defaults)


def make_zone(name="Test Zone Alpha", sort_order=10):
    return LotZone.objects.create(name=name, sort_order=sort_order)


class LotZoneModelTest(TestCase):
    def test_str(self):
        zone = LotZone(name="Test Display Zone")
        self.assertEqual(str(zone), "Test Display Zone")

    def test_ordering(self):
        z2 = LotZone.objects.create(name="Test Beta Zone", sort_order=200)
        z1 = LotZone.objects.create(name="Test Alpha Zone", sort_order=100)
        # z1 (sort_order=100) has a lower sort_order than z2 (sort_order=200),
        # so z1 should appear before z2 in the ordered list
        all_zones = list(LotZone.objects.all())
        idx1 = all_zones.index(z1)
        idx2 = all_zones.index(z2)
        self.assertLess(idx1, idx2)


class LotMoveTaskModelTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="worker", password="testpass123")
        self.shed = make_shed()
        self.from_zone = make_zone("Test Zone From", 10)
        self.to_zone = make_zone("Test Zone To", 40)

    def test_str(self):
        task = LotMoveTask.objects.create(
            shed=self.shed,
            from_zone=self.from_zone,
            to_zone=self.to_zone,
            requested_by=self.user,
        )
        self.assertIn(self.shed.serial, str(task))
        self.assertIn("Open", str(task))

    def test_is_active(self):
        task = LotMoveTask(status=LotMoveTask.Status.IN_PROGRESS)
        self.assertTrue(task.is_active)
        task.status = LotMoveTask.Status.COMPLETED
        self.assertFalse(task.is_active)

    def test_is_closed(self):
        task = LotMoveTask(status=LotMoveTask.Status.COMPLETED)
        self.assertTrue(task.is_closed)
        task.status = LotMoveTask.Status.OPEN
        self.assertFalse(task.is_closed)

    def test_default_status_is_open(self):
        task = LotMoveTask.objects.create(
            shed=self.shed,
            from_zone=self.from_zone,
            to_zone=self.to_zone,
            requested_by=self.user,
        )
        self.assertEqual(task.status, LotMoveTask.Status.OPEN)


class LotMoveRequestViewsTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="mgr", password="testpass123")
        self.client = Client()
        self.client.login(username="mgr", password="testpass123")
        self.shed = make_shed()
        self.from_zone = make_zone("Test Zone From View", 10)
        self.to_zone = make_zone("Test Zone To View", 40)

    def _make_task(self, **kwargs):
        defaults = dict(
            shed=self.shed,
            from_zone=self.from_zone,
            to_zone=self.to_zone,
            requested_by=self.user,
        )
        defaults.update(kwargs)
        return LotMoveTask.objects.create(**defaults)

    # ---- List view ----

    def test_list_view_get(self):
        self._make_task()
        resp = self.client.get(reverse("lot:move_request_list"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, self.shed.serial)

    def test_list_view_excludes_closed(self):
        task = self._make_task(status=LotMoveTask.Status.COMPLETED)
        resp = self.client.get(reverse("lot:move_request_list"))
        self.assertEqual(resp.status_code, 200)
        # completed task should not appear in the open requests table
        # The page says "No open move requests" so the table row with the shed is gone
        tasks_in_context = resp.context["tasks"]
        self.assertNotIn(task, list(tasks_in_context))

    def test_list_requires_login(self):
        self.client.logout()
        resp = self.client.get(reverse("lot:move_request_list"))
        self.assertRedirects(resp, "/accounts/login/?next=/lot/move-requests/")

    # ---- History view ----

    def test_history_view_get(self):
        self._make_task(status=LotMoveTask.Status.COMPLETED)
        resp = self.client.get(reverse("lot:move_request_history"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, self.shed.serial)

    # ---- Create view ----

    def test_create_view_get(self):
        resp = self.client.get(reverse("lot:move_request_create"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Create Move Request")

    def test_create_view_post_valid(self):
        resp = self.client.post(
            reverse("lot:move_request_create"),
            {
                "shed": self.shed.pk,
                "from_zone": self.from_zone.pk,
                "to_zone": self.to_zone.pk,
                "priority": 3,
                "reason": "Test reason",
                "notes": "",
            },
        )
        self.assertEqual(LotMoveTask.objects.count(), 1)
        task = LotMoveTask.objects.first()
        self.assertRedirects(resp, reverse("lot:move_request_detail", args=[task.pk]))

    def test_create_view_post_same_zones_invalid(self):
        resp = self.client.post(
            reverse("lot:move_request_create"),
            {
                "shed": self.shed.pk,
                "from_zone": self.from_zone.pk,
                "to_zone": self.from_zone.pk,  # same zone
                "priority": 3,
                "reason": "",
                "notes": "",
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(LotMoveTask.objects.count(), 0)

    # ---- Detail view ----

    def test_detail_view_get(self):
        task = self._make_task()
        resp = self.client.get(reverse("lot:move_request_detail", args=[task.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, self.shed.serial)

    def test_detail_start_action(self):
        task = self._make_task()
        self.client.post(
            reverse("lot:move_request_detail", args=[task.pk]),
            {"action": "start", "worker_notes": ""},
        )
        task.refresh_from_db()
        self.assertEqual(task.status, LotMoveTask.Status.IN_PROGRESS)
        self.assertIsNotNone(task.started_at)

    def test_detail_complete_action_updates_shed_zone(self):
        task = self._make_task(status=LotMoveTask.Status.IN_PROGRESS)
        self.client.post(
            reverse("lot:move_request_detail", args=[task.pk]),
            {"action": "complete", "worker_notes": ""},
        )
        task.refresh_from_db()
        self.shed.refresh_from_db()
        self.assertEqual(task.status, LotMoveTask.Status.COMPLETED)
        self.assertEqual(self.shed.current_lot_zone, self.to_zone)

    def test_detail_block_requires_notes(self):
        task = self._make_task()
        resp = self.client.post(
            reverse("lot:move_request_detail", args=[task.pk]),
            {"action": "block", "worker_notes": ""},
        )
        self.assertEqual(resp.status_code, 200)
        task.refresh_from_db()
        # should not be blocked — note was required
        self.assertEqual(task.status, LotMoveTask.Status.OPEN)

    def test_detail_block_with_notes_succeeds(self):
        task = self._make_task()
        self.client.post(
            reverse("lot:move_request_detail", args=[task.pk]),
            {"action": "block", "worker_notes": "Cannot move, gate blocked."},
        )
        task.refresh_from_db()
        self.assertEqual(task.status, LotMoveTask.Status.BLOCKED)

    def test_detail_cancel_action(self):
        task = self._make_task()
        self.client.post(
            reverse("lot:move_request_detail", args=[task.pk]),
            {"action": "cancel", "worker_notes": ""},
        )
        task.refresh_from_db()
        self.assertEqual(task.status, LotMoveTask.Status.CANCELLED)

    def test_detail_gmail_url_in_context(self):
        task = self._make_task()
        resp = self.client.get(reverse("lot:move_request_detail", args=[task.pk]))
        self.assertIn("gmail_url", resp.context)
        self.assertIn("mail.google.com", resp.context["gmail_url"])

    # ---- Shed move history ----

    def test_shed_move_history_view(self):
        self._make_task(status=LotMoveTask.Status.COMPLETED)
        resp = self.client.get(reverse("lot:shed_move_history", args=[self.shed.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, self.shed.serial)

    # ---- Create with assigned_to sets ASSIGNED status ----

    def test_create_with_assigned_to_sets_assigned_status(self):
        resp = self.client.post(
            reverse("lot:move_request_create"),
            {
                "shed": self.shed.pk,
                "from_zone": self.from_zone.pk,
                "to_zone": self.to_zone.pk,
                "priority": 2,
                "reason": "",
                "notes": "",
                "assigned_to": self.user.pk,
            },
        )
        self.assertEqual(LotMoveTask.objects.count(), 1)
        task = LotMoveTask.objects.first()
        self.assertEqual(task.status, LotMoveTask.Status.ASSIGNED)
        self.assertRedirects(resp, reverse("lot:move_request_detail", args=[task.pk]))

    def test_create_without_assigned_to_stays_open(self):
        self.client.post(
            reverse("lot:move_request_create"),
            {
                "shed": self.shed.pk,
                "from_zone": self.from_zone.pk,
                "to_zone": self.to_zone.pk,
                "priority": 3,
                "reason": "",
                "notes": "",
            },
        )
        task = LotMoveTask.objects.first()
        self.assertEqual(task.status, LotMoveTask.Status.OPEN)


class LotMoveTaskFormTest(TestCase):
    def setUp(self):
        self.from_zone = make_zone("Test Zone Form From", 10)
        self.to_zone = make_zone("Test Zone Form To", 40)
        self.shed = make_shed(serial="LS264002")

    def test_priority_out_of_range_invalid(self):
        from lot.forms import LotMoveTaskForm

        form = LotMoveTaskForm(
            data={
                "shed": self.shed.pk,
                "from_zone": self.from_zone.pk,
                "to_zone": self.to_zone.pk,
                "priority": 6,
                "reason": "",
                "notes": "",
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn("priority", form.errors)

    def test_priority_in_range_valid(self):
        from lot.forms import LotMoveTaskForm

        for p in range(1, 6):
            form = LotMoveTaskForm(
                data={
                    "shed": self.shed.pk,
                    "from_zone": self.from_zone.pk,
                    "to_zone": self.to_zone.pk,
                    "priority": p,
                    "reason": "",
                    "notes": "",
                }
            )
            self.assertTrue(form.is_valid(), f"priority={p} should be valid")

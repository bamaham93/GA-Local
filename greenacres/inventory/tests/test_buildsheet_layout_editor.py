# file: inventory/tests/test_buildsheet_layout_editor.py
"""
Tests for the drag-and-drop buildsheet layout editor.

Covers:
- Model: BuildsheetLayout and BuildsheetLayoutAuditLog creation
- Views: list, create, editor, save (AJAX), delete
- Permission: only staff users can access
- Audit trail: audit log entries are created on create / save / delete
"""
import json

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from inventory.buildsheet_tool import Buildsheet
from inventory.models import BuildsheetLayout, BuildsheetLayoutAuditLog


class BuildsheetLayoutModelTests(TestCase):
    """Unit tests for BuildsheetLayout and BuildsheetLayoutAuditLog models."""

    def setUp(self):
        self.user = User.objects.create_user(username="builder", password="pass", is_staff=True)

    def test_create_layout(self):
        layout = BuildsheetLayout.objects.create(
            name="Test Layout",
            description="A test",
            is_default=False,
            layout_data={"NED": [240, 2000, 400, 125]},
            created_by=self.user,
        )
        self.assertEqual(str(layout), "Test Layout")
        self.assertEqual(layout.layout_data["NED"], [240, 2000, 400, 125])

    def test_audit_log_str(self):
        layout = BuildsheetLayout.objects.create(name="Log Test", created_by=self.user)
        log = BuildsheetLayoutAuditLog.objects.create(
            layout=layout,
            layout_name=layout.name,
            changed_by=self.user,
            action=BuildsheetLayoutAuditLog.Action.CREATE,
            previous_data={},
            new_data={"NED": [1, 2, 3, 4]},
        )
        self.assertIn("create", str(log).lower())
        self.assertIn("Log Test", str(log))

    def test_audit_log_survives_layout_deletion(self):
        layout = BuildsheetLayout.objects.create(name="To Delete", created_by=self.user)
        log = BuildsheetLayoutAuditLog.objects.create(
            layout=layout,
            layout_name=layout.name,
            changed_by=self.user,
            action=BuildsheetLayoutAuditLog.Action.CREATE,
            previous_data={},
            new_data={},
        )
        layout.delete()
        log.refresh_from_db()
        self.assertIsNone(log.layout)
        self.assertEqual(log.layout_name, "To Delete")


class BuildsheetLayoutViewPermissionTests(TestCase):
    """Ensure non-staff users are redirected from all layout views."""

    def setUp(self):
        self.regular_user = User.objects.create_user(username="reg", password="pass", is_staff=False)
        self.staff_user = User.objects.create_user(username="staff", password="pass", is_staff=True)
        # Create a layout for tests that need a PK
        self.layout = BuildsheetLayout.objects.create(name="Perm Test", created_by=self.staff_user)

    def _assert_redirected_for_non_staff(self, url, method="get", data=None):
        self.client.force_login(self.regular_user)
        if method == "get":
            response = self.client.get(url)
        else:
            response = self.client.post(url, data or {})
        self.assertRedirects(response, reverse("home"), fetch_redirect_response=False)

    def test_list_non_staff(self):
        self._assert_redirected_for_non_staff(reverse("buildsheet_layout_list"))

    def test_editor_non_staff(self):
        self._assert_redirected_for_non_staff(
            reverse("buildsheet_layout_editor", kwargs={"pk": self.layout.pk})
        )

    def test_create_non_staff(self):
        self._assert_redirected_for_non_staff(
            reverse("buildsheet_layout_create"), method="post", data={"name": "X"}
        )

    def test_delete_non_staff(self):
        self._assert_redirected_for_non_staff(
            reverse("buildsheet_layout_delete", kwargs={"pk": self.layout.pk}),
            method="post",
        )

    def test_save_non_staff_returns_403(self):
        self.client.force_login(self.regular_user)
        resp = self.client.post(
            reverse("buildsheet_layout_save", kwargs={"pk": self.layout.pk}),
            content_type="application/json",
            data=json.dumps({"layout_data": {}}),
        )
        self.assertEqual(resp.status_code, 403)


class BuildsheetLayoutListViewTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user(username="staff", password="pass", is_staff=True)
        self.client.force_login(self.staff)

    def test_list_shows_layouts(self):
        BuildsheetLayout.objects.create(name="Layout A", created_by=self.staff)
        BuildsheetLayout.objects.create(name="Layout B", created_by=self.staff)
        resp = self.client.get(reverse("buildsheet_layout_list"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Layout A")
        self.assertContains(resp, "Layout B")

    def test_empty_list_shows_message(self):
        resp = self.client.get(reverse("buildsheet_layout_list"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "No layouts yet")


class BuildsheetLayoutCreateViewTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user(username="staff", password="pass", is_staff=True)
        self.client.force_login(self.staff)

    def test_create_redirects_to_editor(self):
        resp = self.client.post(
            reverse("buildsheet_layout_create"),
            {"name": "My Layout", "description": "Test desc"},
        )
        layout = BuildsheetLayout.objects.get(name="My Layout")
        self.assertRedirects(
            resp,
            reverse("buildsheet_layout_editor", kwargs={"pk": layout.pk}),
            fetch_redirect_response=False,
        )

    def test_create_populates_default_data(self):
        self.client.post(reverse("buildsheet_layout_create"), {"name": "Auto Layout"})
        layout = BuildsheetLayout.objects.get(name="Auto Layout")
        # Should contain at least some of the default element coords
        self.assertIn("NED", layout.layout_data)
        expected = list(Buildsheet.option_coords_painted["NED"])
        self.assertEqual(layout.layout_data["NED"], expected)

    def test_create_logs_audit_entry(self):
        self.client.post(reverse("buildsheet_layout_create"), {"name": "Audit Layout"})
        layout = BuildsheetLayout.objects.get(name="Audit Layout")
        logs = BuildsheetLayoutAuditLog.objects.filter(layout=layout)
        self.assertEqual(logs.count(), 1)
        self.assertEqual(logs.first().action, BuildsheetLayoutAuditLog.Action.CREATE)
        self.assertEqual(logs.first().changed_by, self.staff)

    def test_create_sets_is_default_when_checked(self):
        self.client.post(
            reverse("buildsheet_layout_create"),
            {"name": "Default Layout", "is_default": "on"},
        )
        layout = BuildsheetLayout.objects.get(name="Default Layout")
        self.assertTrue(layout.is_default)


class BuildsheetLayoutEditorViewTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user(username="staff", password="pass", is_staff=True)
        self.client.force_login(self.staff)
        self.layout = BuildsheetLayout.objects.create(
            name="Editor Test",
            layout_data={"NED": [240, 2000, 400, 125]},
            created_by=self.staff,
        )

    def test_editor_renders(self):
        resp = self.client.get(
            reverse("buildsheet_layout_editor", kwargs={"pk": self.layout.pk})
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Editor Test")

    def test_editor_contains_elements_json(self):
        resp = self.client.get(
            reverse("buildsheet_layout_editor", kwargs={"pk": self.layout.pk})
        )
        self.assertEqual(resp.status_code, 200)
        # The template embeds the JSON in a JS variable assignment
        self.assertIn(b"serverData", resp.content)
        self.assertIn(b"NED", resp.content)

    def test_editor_404_for_missing_layout(self):
        resp = self.client.get(
            reverse("buildsheet_layout_editor", kwargs={"pk": 99999})
        )
        self.assertEqual(resp.status_code, 404)


class BuildsheetLayoutSaveViewTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user(username="staff", password="pass", is_staff=True)
        self.client.force_login(self.staff)
        self.layout = BuildsheetLayout.objects.create(
            name="Save Test",
            layout_data={"NED": [240, 2000, 400, 125]},
            created_by=self.staff,
        )

    def _post_save(self, layout_data, note=""):
        return self.client.post(
            reverse("buildsheet_layout_save", kwargs={"pk": self.layout.pk}),
            content_type="application/json",
            data=json.dumps({"layout_data": layout_data, "note": note}),
        )

    def test_save_updates_layout_data(self):
        new_data = {"NED": [300, 2100, 400, 125]}
        resp = self._post_save(new_data)
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["success"])
        self.layout.refresh_from_db()
        self.assertEqual(self.layout.layout_data["NED"], [300, 2100, 400, 125])

    def test_save_creates_audit_log(self):
        new_data = {"NED": [350, 2200, 400, 125]}
        self._post_save(new_data, note="Adjusted position")
        logs = BuildsheetLayoutAuditLog.objects.filter(
            layout=self.layout, action=BuildsheetLayoutAuditLog.Action.UPDATE
        )
        self.assertEqual(logs.count(), 1)
        log = logs.first()
        self.assertEqual(log.changed_by, self.staff)
        self.assertEqual(log.note, "Adjusted position")
        self.assertEqual(log.previous_data["NED"], [240, 2000, 400, 125])
        self.assertEqual(log.new_data["NED"], [350, 2200, 400, 125])

    def test_save_returns_400_for_bad_json(self):
        resp = self.client.post(
            reverse("buildsheet_layout_save", kwargs={"pk": self.layout.pk}),
            content_type="application/json",
            data="not-json",
        )
        self.assertEqual(resp.status_code, 400)

    def test_save_returns_400_for_missing_layout_data(self):
        resp = self._post_save(None)
        self.assertEqual(resp.status_code, 400)

    def test_save_404_for_missing_layout(self):
        resp = self.client.post(
            reverse("buildsheet_layout_save", kwargs={"pk": 99999}),
            content_type="application/json",
            data=json.dumps({"layout_data": {}}),
        )
        self.assertEqual(resp.status_code, 404)


class BuildsheetLayoutDeleteViewTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user(username="staff", password="pass", is_staff=True)
        self.client.force_login(self.staff)

    def test_delete_removes_layout(self):
        layout = BuildsheetLayout.objects.create(name="To Delete", created_by=self.staff)
        pk = layout.pk
        resp = self.client.post(reverse("buildsheet_layout_delete", kwargs={"pk": pk}))
        self.assertRedirects(resp, reverse("buildsheet_layout_list"), fetch_redirect_response=False)
        self.assertFalse(BuildsheetLayout.objects.filter(pk=pk).exists())

    def test_delete_creates_audit_log(self):
        layout = BuildsheetLayout.objects.create(
            name="Audit Delete",
            layout_data={"NED": [1, 2, 3, 4]},
            created_by=self.staff,
        )
        self.client.post(reverse("buildsheet_layout_delete", kwargs={"pk": layout.pk}))
        logs = BuildsheetLayoutAuditLog.objects.filter(
            layout_name="Audit Delete", action=BuildsheetLayoutAuditLog.Action.DELETE
        )
        self.assertEqual(logs.count(), 1)
        self.assertEqual(logs.first().previous_data["NED"], [1, 2, 3, 4])

    def test_delete_404_for_missing_layout(self):
        resp = self.client.post(reverse("buildsheet_layout_delete", kwargs={"pk": 99999}))
        self.assertEqual(resp.status_code, 404)

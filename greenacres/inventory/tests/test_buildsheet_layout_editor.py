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
import shutil
import tempfile
from io import BytesIO

from django.contrib.auth.models import User
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from reportlab.pdfgen import canvas

from inventory.buildsheet_tool import Buildsheet
from inventory.models import BuildsheetLayout, BuildsheetLayoutAuditLog, ShedOption


def _pdf_bytes(label="PDF TEMPLATE"):
    buffer = BytesIO()
    c = canvas.Canvas(buffer, pagesize=(612, 792))
    c.drawString(72, 720, label)
    c.save()
    return buffer.getvalue()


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
        self.media_root = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.media_root, ignore_errors=True)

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
        # Should contain at least the NED element in the new dict format
        self.assertIn("NED", layout.layout_data)
        ned = layout.layout_data["NED"]
        # New format: element descriptor dict with type, x, y, w, h
        self.assertIsInstance(ned, dict)
        self.assertEqual(ned["type"], "circle")
        self.assertEqual(ned["anchor"], "center")
        self.assertEqual(ned["x"], 240)
        self.assertEqual(ned["y"], 2000)
        self.assertEqual(ned["w"], 400)
        self.assertEqual(ned["h"], 125)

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

    def test_create_accepts_pdf_template_upload(self):
        with override_settings(MEDIA_ROOT=self.media_root):
            resp = self.client.post(
                reverse("buildsheet_layout_create"),
                {
                    "name": "PDF Layout",
                    "background_pdf": SimpleUploadedFile(
                        "template.pdf",
                        _pdf_bytes(),
                        content_type="application/pdf",
                    ),
                },
            )

        layout = BuildsheetLayout.objects.get(name="PDF Layout")
        self.assertRedirects(
            resp,
            reverse("buildsheet_layout_editor", kwargs={"pk": layout.pk}),
            fetch_redirect_response=False,
        )
        self.assertTrue(layout.background_pdf.name.endswith(".pdf"))

    def test_create_rejects_non_pdf_template_upload(self):
        with override_settings(MEDIA_ROOT=self.media_root):
            resp = self.client.post(
                reverse("buildsheet_layout_create"),
                {
                    "name": "Bad Upload",
                    "background_pdf": SimpleUploadedFile(
                        "template.txt",
                        b"not a pdf",
                        content_type="text/plain",
                    ),
                },
            )

        self.assertRedirects(
            resp,
            reverse("buildsheet_layout_list"),
            fetch_redirect_response=False,
        )
        self.assertFalse(BuildsheetLayout.objects.filter(name="Bad Upload").exists())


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

    def test_editor_offers_direct_shed_option_selection(self):
        option = ShedOption.objects.create(name="Ridge Vent", code="SORV")

        resp = self.client.get(
            reverse("buildsheet_layout_editor", kwargs={"pk": self.layout.pk})
        )

        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'id="new-elem-options"')
        self.assertContains(resp, 'id="props-options"')
        self.assertContains(resp, f'<option value="{option.pk}">Ridge Vent</option>')
        self.assertNotContains(resp, "EBMS product code")

    def test_editor_hydrates_legacy_mapping_as_direct_option_selection(self):
        option = ShedOption.objects.create(name="Ridge Vent", code="SORV")
        self.layout.layout_data = {
            "Ridge Vent": {
                "type": "circle",
                "x": 240,
                "y": 2000,
                "w": 400,
                "h": 125,
                "text": "",
            }
        }
        self.layout.save(update_fields=["layout_data"])

        resp = self.client.get(
            reverse("buildsheet_layout_editor", kwargs={"pk": self.layout.pk})
        )

        content = resp.content.decode()
        self.assertIn('shed_option_ids', content)
        self.assertIn(str(option.pk), content)

    def test_editor_canvas_uses_final_pdf_aspect_ratio(self):
        resp = self.client.get(
            reverse("buildsheet_layout_editor", kwargs={"pk": self.layout.pk})
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "aspect-ratio: 612 / 792")
        self.assertContains(resp, 'data-orig-width="2478"')
        self.assertContains(resp, 'data-orig-height="3228"')
        self.assertContains(resp, 'data-target-width="612"')
        self.assertContains(resp, 'data-target-height="792"')

    def test_editor_save_button_is_enabled_by_default(self):
        resp = self.client.get(
            reverse("buildsheet_layout_editor", kwargs={"pk": self.layout.pk})
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'id="btn-save" class="btn btn-success"')
        self.assertNotContains(
            resp,
            'id="btn-save" class="btn btn-success" disabled',
        )


    def test_editor_dev_mode_flag_enabled_by_query_param(self):
        resp = self.client.get(
            reverse("buildsheet_layout_editor", kwargs={"pk": self.layout.pk}) + "?dev=1"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "DEV MODE")
        self.assertContains(resp, 'id="dev-mode-toggle"')
        self.assertContains(resp, "checked")

    def test_editor_includes_coordinate_discovery_controls(self):
        resp = self.client.get(
            reverse("buildsheet_layout_editor", kwargs={"pk": self.layout.pk})
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Coordinate Discovery")
        self.assertContains(resp, 'id="coord-readout"')
        self.assertContains(resp, 'id="btn-copy-coords"')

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
        new_data = {"NED": {"type": "circle", "x": 300, "y": 2100, "w": 400, "h": 125, "text": ""}}
        resp = self._post_save(new_data)
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["success"])
        self.layout.refresh_from_db()
        ned = self.layout.layout_data["NED"]
        self.assertEqual(ned["x"], 300)
        self.assertEqual(ned["y"], 2100)
        self.assertEqual(ned["shed_option_ids"], [])

    def test_save_creates_audit_log(self):
        new_data = {"NED": {"type": "circle", "x": 350, "y": 2200, "w": 400, "h": 125, "text": ""}}
        self._post_save(new_data, note="Adjusted position")
        logs = BuildsheetLayoutAuditLog.objects.filter(
            layout=self.layout, action=BuildsheetLayoutAuditLog.Action.UPDATE
        )
        self.assertEqual(logs.count(), 1)
        log = logs.first()
        self.assertEqual(log.changed_by, self.staff)
        self.assertEqual(log.note, "Adjusted position")
        # Previous data was stored in legacy list format; new data uses dict format
        self.assertIn("NED", log.previous_data)
        self.assertEqual(log.new_data["NED"]["x"], 350)
        self.assertEqual(log.new_data["NED"]["y"], 2200)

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

    def test_save_persists_direct_shed_option_ids(self):
        option = ShedOption.objects.create(name="Ridge Vent", code="SORV")
        new_data = {
            "option_1": {
                "type": "circle",
                "x": 300,
                "y": 2100,
                "w": 400,
                "h": 125,
                "text": "",
                "shed_option_ids": [option.pk],
            }
        }

        resp = self._post_save(new_data)

        self.assertEqual(resp.status_code, 200)
        self.layout.refresh_from_db()
        self.assertEqual(
            self.layout.layout_data["option_1"]["shed_option_ids"],
            [option.pk],
        )

    def test_save_rejects_option_assigned_to_two_elements(self):
        option = ShedOption.objects.create(name="Ridge Vent", code="SORV")
        elem = {
            "type": "circle",
            "x": 300,
            "y": 2100,
            "w": 400,
            "h": 125,
            "text": "",
            "shed_option_ids": [option.pk],
        }

        resp = self._post_save({"first": elem, "second": elem})

        self.assertEqual(resp.status_code, 400)
        self.assertIn("Ridge Vent", resp.json()["error"])


class ShedOptionAdminBuildsheetTests(TestCase):
    def test_legacy_element_key_is_not_exposed_to_users(self):
        from inventory.admin import ShedOptionAdmin

        self.assertNotIn("buildsheet_element_key", ShedOptionAdmin.list_display)
        self.assertNotIn("buildsheet_element_key", ShedOptionAdmin.search_fields)
        self.assertNotIn("buildsheet_element_key", str(ShedOptionAdmin.fieldsets))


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
            layout_data={"NED": {"type": "circle", "x": 1, "y": 2, "w": 3, "h": 4, "text": ""}},
            created_by=self.staff,
        )
        self.client.post(reverse("buildsheet_layout_delete", kwargs={"pk": layout.pk}))
        logs = BuildsheetLayoutAuditLog.objects.filter(
            layout_name="Audit Delete", action=BuildsheetLayoutAuditLog.Action.DELETE
        )
        self.assertEqual(logs.count(), 1)
        self.assertIn("NED", logs.first().previous_data)

    def test_delete_404_for_missing_layout(self):
        resp = self.client.post(reverse("buildsheet_layout_delete", kwargs={"pk": 99999}))
        self.assertEqual(resp.status_code, 404)


class BuildsheetLayoutElementTypesTests(TestCase):
    """Tests for the new element-type functionality (circle / box / text)."""

    def setUp(self):
        self.staff = User.objects.create_user(username="staff", password="pass", is_staff=True)
        self.client.force_login(self.staff)
        self.layout = BuildsheetLayout.objects.create(
            name="Type Test",
            layout_data={
                "MyCircle": {"type": "circle", "x": 100, "y": 200, "w": 150, "h": 75, "text": ""},
                "MyBox":    {"type": "box",    "x": 300, "y": 400, "w": 200, "h": 50, "text": ""},
                "MyText":   {"type": "text",   "x": 500, "y": 600, "w": 180, "h": 30, "text": "Hello"},
            },
            created_by=self.staff,
        )

    def _save(self, layout_data, note=""):
        return self.client.post(
            reverse("buildsheet_layout_save", kwargs={"pk": self.layout.pk}),
            content_type="application/json",
            data=json.dumps({"layout_data": layout_data, "note": note}),
        )

    # ------------------------------------------------------------------
    # Default data uses the new dict schema
    # ------------------------------------------------------------------
    def test_default_layout_data_uses_dict_schema(self):
        from inventory.views import _default_layout_data
        data = _default_layout_data()
        for name, elem in data.items():
            self.assertIsInstance(elem, dict, msg=f"Element {name!r} is not a dict")
            self.assertIn("type", elem)
            self.assertIn("anchor", elem)
            self.assertIn("x", elem)
            self.assertIn("y", elem)
            self.assertIn("w", elem)
            self.assertIn("h", elem)
            self.assertIn("text", elem)
        self.assertIn("attr_serial", data)
        self.assertIn("attr_pickup_date", data)
        self.assertIn("attr_color_column_doors", data)
        self.assertIn("attr_color_row_Whi", data)
        self.assertEqual(data["NED"]["anchor"], "center")
        self.assertEqual(data["attr_serial"]["anchor"], "bottom_left")
        self.assertEqual(data["attr_color_column_doors"]["anchor"], "bottom_left")

    # ------------------------------------------------------------------
    # _normalise_element handles legacy list format
    # ------------------------------------------------------------------
    def test_normalise_element_from_list(self):
        result = Buildsheet._normalise_element([240, 2000, 400, 125])
        self.assertEqual(result["type"], "circle")
        self.assertEqual(result["anchor"], "center")
        self.assertEqual(result["x"], 240)
        self.assertEqual(result["y"], 2000)
        self.assertEqual(result["w"], 400)
        self.assertEqual(result["h"], 125)
        self.assertEqual(result["text"], "")

    def test_normalise_element_from_dict(self):
        raw = {"type": "box", "x": 10, "y": 20, "w": 30, "h": 40, "text": "Hi"}
        result = Buildsheet._normalise_element(raw)
        self.assertEqual(result["type"], "box")
        self.assertEqual(result["anchor"], "center")
        self.assertEqual(result["text"], "Hi")

    def test_normalise_element_preserves_direct_option_ids(self):
        result = Buildsheet._normalise_element(
            {
                "type": "circle",
                "x": 10,
                "y": 20,
                "shed_option_ids": [9, "3", 9, "invalid"],
            }
        )
        self.assertEqual(result["shed_option_ids"], [3, 9])

    def test_normalise_element_defaults_missing_fields(self):
        result = Buildsheet._normalise_element({"x": 5, "y": 6})
        self.assertEqual(result["type"], "circle")
        self.assertEqual(result["anchor"], "center")
        self.assertEqual(result["w"], 150)
        self.assertEqual(result["h"], 75)

    def test_normalise_named_element_infers_field_anchor(self):
        result = Buildsheet._normalise_named_element(
            "attr_serial",
            {"type": "box", "x": 10, "y": 20, "w": 30, "h": 40, "text": ""},
        )
        self.assertEqual(result["type"], "box")
        self.assertEqual(result["anchor"], "bottom_left")

    # ------------------------------------------------------------------
    # Save normalises legacy list data
    # ------------------------------------------------------------------
    def test_save_normalises_legacy_list_format(self):
        resp = self._save({"LegacyElem": [100, 200, 300, 400]})
        self.assertEqual(resp.status_code, 200)
        self.layout.refresh_from_db()
        elem = self.layout.layout_data["LegacyElem"]
        self.assertIsInstance(elem, dict)
        self.assertEqual(elem["type"], "circle")
        self.assertEqual(elem["x"], 100)

    # ------------------------------------------------------------------
    # Save can add new elements of any type
    # ------------------------------------------------------------------
    def test_save_adds_new_box_element(self):
        existing = dict(self.layout.layout_data)
        existing["NewBox"] = {"type": "box", "x": 50, "y": 60, "w": 100, "h": 40, "text": ""}
        resp = self._save(existing)
        self.assertEqual(resp.status_code, 200)
        self.layout.refresh_from_db()
        self.assertIn("NewBox", self.layout.layout_data)
        self.assertEqual(self.layout.layout_data["NewBox"]["type"], "box")

    def test_save_adds_new_text_element(self):
        existing = dict(self.layout.layout_data)
        existing["MyLabel"] = {"type": "text", "x": 10, "y": 20, "w": 100, "h": 20, "text": "Sample"}
        resp = self._save(existing)
        self.assertEqual(resp.status_code, 200)
        self.layout.refresh_from_db()
        self.assertEqual(self.layout.layout_data["MyLabel"]["type"], "text")
        self.assertEqual(self.layout.layout_data["MyLabel"]["text"], "Sample")

    def test_save_preserves_dynamic_text_tokens(self):
        existing = dict(self.layout.layout_data)
        existing["WindowBoxColor"] = {
            "type": "text",
            "x": 10,
            "y": 20,
            "w": 100,
            "h": 20,
            "text": "{{window_box_color}}",
        }
        resp = self._save(existing)
        self.assertEqual(resp.status_code, 200)
        self.layout.refresh_from_db()
        self.assertEqual(
            self.layout.layout_data["WindowBoxColor"]["text"],
            "{{window_box_color}}",
        )

    # ------------------------------------------------------------------
    # Save can remove elements (by omitting them from layout_data)
    # ------------------------------------------------------------------
    def test_save_deletes_element_by_omission(self):
        # Send a layout_data that does NOT include MyCircle
        only_box = {"MyBox": {"type": "box", "x": 300, "y": 400, "w": 200, "h": 50, "text": ""}}
        resp = self._save(only_box)
        self.assertEqual(resp.status_code, 200)
        self.layout.refresh_from_db()
        self.assertNotIn("MyCircle", self.layout.layout_data)
        self.assertIn("MyBox", self.layout.layout_data)

    # ------------------------------------------------------------------
    # Editor page embeds element JSON with type information
    # ------------------------------------------------------------------
    def test_editor_embeds_typed_elements_json(self):
        resp = self.client.get(
            reverse("buildsheet_layout_editor", kwargs={"pk": self.layout.pk})
        )
        self.assertEqual(resp.status_code, 200)
        content = resp.content.decode()
        self.assertIn('id="buildsheet-preview-layer"', content)
        self.assertIn('id="layout-overlay"', content)
        self.assertIn("inventory/interact.min.js", content)
        self.assertNotIn("cdn.jsdelivr.net/npm/interactjs", content)
        self.assertNotIn("l8MXwHYuHtnqyIuBqnFMGkLYVKPCPiWKa7yPtPOhqd8", content)
        self.assertIn("serverData", content)
        self.assertIn('"type"', content)
        self.assertIn("MyCircle", content)
        self.assertIn("MyBox", content)
        self.assertIn("MyText", content)

    def test_editor_exposes_dynamic_text_fields_for_both_text_inputs(self):
        resp = self.client.get(
            reverse("buildsheet_layout_editor", kwargs={"pk": self.layout.pk})
        )
        self.assertEqual(resp.status_code, 200)
        content = resp.content.decode()
        self.assertIn('id="new-elem-dynamic-field"', content)
        self.assertIn('id="props-dynamic-field"', content)
        self.assertIn('value="{{window_box_color}}"', content)
        self.assertIn("Window box color", content)
        self.assertIn('value="{{window_grid_color}}"', content)
        self.assertIn("Window grid color", content)

    def test_editor_embeds_pdf_template_when_present(self):
        self.layout.background_pdf.name = "buildsheet_backgrounds/template.pdf"
        self.layout.save(update_fields=["background_pdf"])

        resp = self.client.get(
            reverse("buildsheet_layout_editor", kwargs={"pk": self.layout.pk})
        )

        self.assertEqual(resp.status_code, 200)
        content = resp.content.decode()
        self.assertIn('id="buildsheet-pdf-bg"', content)
        self.assertIn("<iframe", content)
        self.assertIn(
            reverse("buildsheet_layout_pdf_preview", kwargs={"pk": self.layout.pk}),
            content,
        )

    def test_pdf_preview_endpoint_allows_same_origin_frame(self):
        media_root = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(media_root, ignore_errors=True))

        with override_settings(MEDIA_ROOT=media_root):
            self.layout.background_pdf.save(
                "template.pdf",
                ContentFile(_pdf_bytes()),
                save=True,
            )
            resp = self.client.get(
                reverse("buildsheet_layout_pdf_preview", kwargs={"pk": self.layout.pk})
            )

        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["X-Frame-Options"], "SAMEORIGIN")
        self.assertEqual(resp["Content-Type"], "application/pdf")
        self.assertIn("inline", resp["Content-Disposition"])

    # ------------------------------------------------------------------
    # Admin edit page includes link to visual editor
    # ------------------------------------------------------------------
    def test_admin_changelist_has_editor_link(self):
        self.staff.is_superuser = True
        self.staff.save()
        resp = self.client.get("/admin/inventory/buildsheetlayout/")
        self.assertEqual(resp.status_code, 200)
        editor_url = reverse("buildsheet_layout_editor", kwargs={"pk": self.layout.pk})
        self.assertIn(editor_url, resp.content.decode())

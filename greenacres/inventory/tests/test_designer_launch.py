"""Launching and adjusting a Designer working copy must not update CrossCut."""

from django.contrib.auth.models import User
from django.core import mail
from django.forms.models import model_to_dict
from django.template.loader import render_to_string
from django.test import TestCase
from django.urls import reverse
from inventory.forms import ShedOptionFormSet
from inventory.models import FloorplanPlacement, Shed, ShedOption, ShedOptionAssignment


class DesignerLaunchTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="designer-launch")
        self.shed = Shed.objects.create(
            serial="LS123456",
            width="12",
            length="20",
            style=Shed.Style.A_FRAME,
            status=Shed.Status.TO_ORDER,
            siding_painted=True,
            siding_color="IrOre",
            trim_color="LGray",
            roofing_color="DBla",
        )
        self.url = reverse("designer_open", args=[self.shed.pk])

    def test_authenticated_get_only_and_missing_shed(self):
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.client.force_login(self.user)
        self.assertEqual(self.client.post(self.url).status_code, 405)
        self.assertEqual(
            self.client.get(reverse("designer_open", args=[99999])).status_code, 404
        )

    def test_launch_contains_occurrences_and_source_without_mutation_or_email(self):
        window = ShedOption.objects.create(name="18x27 Window", is_locatable=True)
        assignment = ShedOptionAssignment.objects.create(
            shed=self.shed, option=window, quantity=3
        )
        for index, offset in [(1, 3), (2, 15)]:
            FloorplanPlacement.objects.create(
                shed=self.shed,
                option_assignment=assignment,
                placement_index=index,
                pos_x=0,
                pos_y=offset,
                wall="left",
            )
        shutter = ShedOption.objects.create(name="Shutters")
        ShedOptionAssignment.objects.create(shed=self.shed, option=shutter)
        before = model_to_dict(self.shed)
        placements = list(FloorplanPlacement.objects.values())
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="designer-import"')
        payload = response.context["designer_import"]
        self.assertEqual(payload["source"]["shed_id"], self.shed.pk)
        self.assertEqual(len(payload["options"][0]["occurrences"]), 3)
        self.assertIsNone(payload["options"][0]["occurrences"][2]["placement"])
        self.assertIn("no-store", response["Cache-Control"])
        self.shed.refresh_from_db()
        self.assertEqual(model_to_dict(self.shed), before)
        self.assertEqual(list(FloorplanPlacement.objects.values()), placements)
        self.assertEqual(len(mail.outbox), 0)

    def test_all_row_templates_and_edit_share_the_same_launch(self):
        self.client.force_login(self.user)
        for template, collection in [
            ("ordered_sheds", "ordered_sheds"),
            ("to_order_shed_table", "sheds_to_order"),
            ("wishlist_table", "shed_list"),
        ]:
            html = render_to_string(
                f"inventory/{template}.html", {collection: [self.shed]}, request=None
            )
            self.assertIn(f'href="{self.url}"', html)
            self.assertIn("Open in 3D", html)
        response = self.client.get(reverse("edit_shed", args=[self.shed.pk]))
        self.assertContains(response, f'href="{self.url}"')
        self.assertContains(response, "Save and open in 3D")

    def _edit_data(self):
        formset = ShedOptionFormSet(instance=self.shed)
        prefix = formset.prefix
        return {
            "serial": self.shed.serial,
            "width": self.shed.width,
            "length": self.shed.length,
            "style": self.shed.style,
            "siding_painted": "on",
            "siding_color": self.shed.siding_color,
            "trim_color": self.shed.trim_color,
            "roofing_color": self.shed.roofing_color,
            "status": self.shed.status,
            "notes": "Explicitly saved before opening",
            "open_in_3d": "1",
            f"{prefix}-TOTAL_FORMS": str(formset.total_form_count()),
            f"{prefix}-INITIAL_FORMS": "0",
            f"{prefix}-MIN_NUM_FORMS": "0",
            f"{prefix}-MAX_NUM_FORMS": "1000",
        }

    def test_explicit_save_then_launch_and_validation_failure(self):
        self.client.force_login(self.user)
        url = reverse("edit_shed", args=[self.shed.pk])
        data = self._edit_data()
        data["width"] = "invalid"
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 200)
        self.shed.refresh_from_db()
        self.assertNotEqual(self.shed.notes, data["notes"])
        response = self.client.post(url, self._edit_data())
        self.assertRedirects(response, self.url, fetch_redirect_response=False)
        self.shed.refresh_from_db()
        self.assertEqual(self.shed.notes, "Explicitly saved before opening")

    def test_json_script_escapes_source_names(self):
        option = ShedOption.objects.create(name="</script><script>alert(1)</script>")
        ShedOptionAssignment.objects.create(shed=self.shed, option=option)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertNotContains(response, option.name)
        self.assertContains(response, "\\u003C/script\\u003E")

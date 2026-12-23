from django.test import TestCase

from inventory.forms import ShedOptionAssignmentForm
from inventory.models import ShedOption


class ShedOptionAssignmentFormDefaultsTests(TestCase):
    def test_default_note_is_applied_when_note_left_blank(self):
        option = ShedOption.objects.create(
            name="Ridge Vent", code="SORV", default_note="Install centered"
        )
        form = ShedOptionAssignmentForm(
            data={"option": option.pk, "quantity": "", "note": ""}
        )

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["quantity"], 1)
        self.assertEqual(form.cleaned_data["note"], "Install centered")

    def test_window_box_color_is_kept_for_window_box(self):
        option = ShedOption.objects.create(name="Window Box", code="SOWB")
        form = ShedOptionAssignmentForm(
            data={"option": option.pk, "quantity": "1", "color": "Whi", "note": ""}
        )

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["color"], "Whi")

    def test_color_is_cleared_for_other_options(self):
        option = ShedOption.objects.create(name="Ridge Vent", code="SORV")
        form = ShedOptionAssignmentForm(
            data={"option": option.pk, "quantity": "1", "color": "Whi", "note": ""}
        )

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["color"], "")
        self.assertEqual(form.cleaned_data["window_grid_color"], "")

    def test_window_grid_color_choices_follow_requested_order(self):
        choices = list(ShedOptionAssignmentForm().fields["window_grid_color"].choices)

        self.assertEqual(
            choices,
            [
                ("", "---------"),
                ("Whi", "White"),
                ("Brown", "Brown"),
                ("Black", "Black"),
            ],
        )

    def test_window_grid_color_is_kept_for_window_box(self):
        option = ShedOption.objects.create(name="Window Box", code="SOWB")
        form = ShedOptionAssignmentForm(
            data={
                "option": option.pk,
                "quantity": "1",
                "color": "Whi",
                "window_grid_color": "Brown",
                "note": "",
            }
        )

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["window_grid_color"], "Brown")

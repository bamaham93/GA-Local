from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from inventory.forms import ShedOptionFormSet
from inventory.models import Shed, ShedOption, ShedOptionAssignment


class EditShedOptionValidationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="shed-option-editor")
        cls.shed = Shed.objects.create(
            serial="LS000301",
            width="10",
            length="16",
            style="M",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status="inv",
        )
        cls.option = ShedOption.objects.create(name="Ridge Vent", code="SORV")

    def setUp(self):
        self.client.force_login(self.user)
        self.url = reverse("edit_shed", args=[self.shed.pk])

    def post(self, rows, initial=0):
        prefix = ShedOptionFormSet(instance=self.shed).prefix
        data = {
            "serial": self.shed.serial,
            "width": self.shed.width,
            "length": self.shed.length,
            "style": self.shed.style,
            "siding_painted": "on",
            "siding_color": self.shed.siding_color,
            "trim_color": self.shed.trim_color,
            "roofing_color": self.shed.roofing_color,
            "status": self.shed.status,
            "order_date": "2026-12-14",
            f"{prefix}-TOTAL_FORMS": len(rows),
            f"{prefix}-INITIAL_FORMS": initial,
        }
        for i, row in enumerate(rows):
            for field, value in row.items():
                data[f"{prefix}-{i}-{field}"] = value
        return self.client.post(self.url, data)

    def test_partial_new_option_row_does_not_save_shed_or_assignment(self):
        for row in (
            {"quantity": "2"},
            {"note": "leave unpainted"},
            {"color": "Whi"},
            {"window_grid_color": "Brown"},
        ):
            with self.subTest(row=row):
                response = self.post([row])
                self.assertContains(response, "Choose an option for this row.")
                self.assertIn(
                    "option", response.context["option_formset"].forms[0].errors
                )
                self.shed.refresh_from_db()
                self.assertIsNone(self.shed.order_date)
                self.assertFalse(self.shed.option_links.exists())

    def test_clearing_existing_option_without_remove_retains_assignment(self):
        assignment = ShedOptionAssignment.objects.create(
            shed=self.shed, option=self.option, quantity=2
        )
        response = self.post([{"id": assignment.pk, "quantity": "2"}], initial=1)
        self.assertContains(response, "Choose an option for this row.")
        assignment.refresh_from_db()
        self.assertEqual(assignment.option_id, self.option.pk)
        self.assertEqual(assignment.quantity, 2)

    def test_explicit_removal_works_with_blank_option(self):
        assignment = ShedOptionAssignment.objects.create(
            shed=self.shed, option=self.option, quantity=2
        )
        response = self.post(
            [{"id": assignment.pk, "quantity": "2", "DELETE": "on"}], initial=1
        )
        self.assertRedirects(response, self.url, fetch_redirect_response=False)
        self.assertFalse(self.shed.option_links.exists())

    def test_blank_new_row_ignored_and_selected_option_defaults_to_one(self):
        response = self.post([{}, {"option": self.option.pk}])
        self.assertRedirects(response, self.url, fetch_redirect_response=False)
        assignment = self.shed.option_links.get()
        self.assertEqual(
            (assignment.option_id, assignment.quantity), (self.option.pk, 1)
        )

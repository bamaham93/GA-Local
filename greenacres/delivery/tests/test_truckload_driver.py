from datetime import date
from unittest.mock import patch

import pytest
from delivery.forms import TruckLoadDriverForm
from django.contrib import admin
from django.contrib.auth.models import Group, User
from django.db.models.deletion import ProtectedError
from django.test import RequestFactory, TestCase
from django.urls import reverse
from inventory.models import TruckLoad, TruckLoadDriver
from inventory.services.shed_transitions import receive_load


@pytest.mark.fast
class TruckLoadDriverTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user(username="dispatcher", is_staff=True)
        self.reader = User.objects.create_user(username="reader")
        self.load = TruckLoad.objects.create(
            year=2026, load_number=652, pickup_date=date(2026, 12, 15)
        )
        self.first = TruckLoadDriver.objects.create(display_name="Driver One")
        self.second = TruckLoadDriver.objects.create(display_name="Driver Two")
        self.inactive = TruckLoadDriver.objects.create(
            display_name="Former Driver", active=False
        )
        self.url = reverse("update_load_driver", args=[self.load.pk])
        self.review = reverse("review_load", args=[self.load.pk])

    def assign(self, value):
        response = self.client.post(self.url, {"driver": value})
        self.assertRedirects(response, self.review, fetch_redirect_response=False)
        self.load.refresh_from_db()

    def test_default_assign_reassign_and_clear(self):
        self.assertIsNone(self.load.driver_id)
        self.client.force_login(self.staff)
        response = self.client.get(self.review)
        self.assertContains(response, "Unassigned")
        self.assertContains(response, self.url)
        self.assertContains(response, self.first.display_name)
        self.assertNotContains(response, self.inactive.display_name)
        self.assign(self.first.pk)
        self.assertEqual(self.load.driver_id, self.first.pk)
        response = self.client.get(self.review)
        self.assertContains(response, self.first.display_name)
        self.assertEqual(
            response.context["driver_form"].initial["driver"], self.first.pk
        )
        self.assign(self.second.pk)
        self.assertEqual(self.load.driver_id, self.second.pk)
        self.assign("")
        self.assertIsNone(self.load.driver_id)

    def test_requires_authorization_and_post(self):
        self.assertEqual(
            self.client.post(self.url, {"driver": self.first.pk}).status_code, 302
        )
        self.client.force_login(self.reader)
        self.assertEqual(
            self.client.post(self.url, {"driver": self.first.pk}).status_code, 403
        )
        self.assertNotContains(self.client.get(self.review), self.url)
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.load.refresh_from_db()
        self.assertIsNone(self.load.driver_id)

    def test_deactivation_preserves_history_and_blocks_new_assignment(self):
        self.client.force_login(self.staff)
        self.assign(self.first.pk)
        self.first.active = False
        self.first.save(update_fields=["active"])
        response = self.client.get(self.review)
        self.assertContains(response, "Driver One (inactive)")
        self.assertNotContains(response, self.inactive.display_name)
        self.assign(self.first.pk)
        self.assertEqual(self.load.driver_id, self.first.pk)
        self.assign(self.inactive.pk)
        self.assertEqual(self.load.driver_id, self.first.pk)
        self.client.force_login(self.reader)
        self.assertContains(self.client.get(self.review), self.first.display_name)
        self.assertNotContains(self.client.get(self.review), self.url)
        self.client.force_login(self.staff)
        self.assign(self.second.pk)
        self.assertEqual(self.load.driver_id, self.second.pk)
        self.assign(self.first.pk)
        self.assertEqual(self.load.driver_id, self.second.pk)

    def test_invalid_and_omitted_values_do_not_clear_assignment(self):
        self.client.force_login(self.staff)
        self.assign(self.first.pk)
        self.assign("not-a-driver")
        self.assertEqual(self.load.driver_id, self.first.pk)
        self.client.post(self.url, {})
        self.load.refresh_from_db()
        self.assertEqual(self.load.driver_id, self.first.pk)

    def test_other_load_edit_and_order_receive_preserve_assignment(self):
        self.client.force_login(self.staff)
        self.assign(self.first.pk)
        self.first.active = False
        self.first.save(update_fields=["active"])
        self.client.post(
            reverse("update_load_dates", args=[self.load.pk]),
            {"pickup_date": "2026-12-16"},
        )
        self.load.refresh_from_db()
        self.assertEqual(self.load.pickup_date, date(2026, 12, 16))
        self.assertEqual(self.load.driver_id, self.first.pk)
        self.client.post(reverse("mark_load_ordered", args=[self.load.pk]))
        self.load.refresh_from_db()
        self.assertTrue(self.load.ordered)
        self.assertEqual(self.load.driver_id, self.first.pk)
        receive_load(self.load, self.staff)
        self.load.refresh_from_db()
        self.assertIsNotNone(self.load.received_date)
        self.assertEqual(self.load.driver_id, self.first.pk)
        with self.assertRaises(ProtectedError):
            self.first.delete()

    def test_autosave_reports_result_without_queueing_page_messages(self):
        self.client.force_login(self.staff)
        headers = {"Accept": "application/json"}
        response = self.client.post(
            self.url, {"driver": self.first.pk}, headers=headers
        )
        self.assertEqual(response.status_code, 200)
        response = self.client.post(
            self.url, {"driver": self.inactive.pk}, headers=headers
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("Driver:", response.json()["message"])
        self.load.refresh_from_db()
        self.assertEqual(self.load.driver_id, self.first.pk)
        self.assertEqual(list(self.client.get(self.review).context["messages"]), [])

    def test_driver_assignment_does_not_run_load_save_hooks(self):
        self.client.force_login(self.staff)
        with patch.object(TruckLoad, "save") as save:
            self.assign(self.first.pk)
        save.assert_not_called()
        self.assertEqual(self.load.driver_id, self.first.pk)

    def test_management_can_assign_and_maintain_roster(self):
        manager = User.objects.create_user(username="manager", is_staff=True)
        manager.groups.add(Group.objects.get_or_create(name="Management")[0])
        self.client.force_login(manager)
        self.assign(self.first.pk)
        self.assertEqual(self.load.driver_id, self.first.pk)
        roster = admin.site._registry[TruckLoadDriver]
        request = RequestFactory().get("/")
        request.user = manager
        self.assertTrue(roster.has_add_permission(request))
        self.assertTrue(roster.has_change_permission(request))
        self.assertFalse(roster.has_delete_permission(request))
        request.user = self.staff
        self.assertFalse(roster.has_add_permission(request))
        self.assertFalse(roster.has_change_permission(request))

    def test_new_form_only_offers_active_drivers(self):
        form = TruckLoadDriverForm(load=self.load)
        self.assertQuerySetEqual(
            form.fields["driver"].queryset, [self.first, self.second]
        )

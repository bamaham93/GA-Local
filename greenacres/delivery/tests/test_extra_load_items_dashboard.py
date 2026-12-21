from datetime import date
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from inventory.models import ExtraLoadItem, TruckLoad


class ExtraLoadItemsDashboardTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="extras", password="pw")

    def _load(self, year=2026, number=4, pickup=None, received=None):
        return TruckLoad.objects.create(
            year=year,
            load_number=number,
            pickup_date=pickup,
            received_date=received,
        )

    def test_requires_login(self):
        response = self.client.get(reverse("extra_load_items_dashboard"))

        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login", response["Location"])

    def test_groups_unassigned_first_and_keeps_assigned_details(self):
        self.client.force_login(self.user)
        load = self._load(
            year=2026,
            number=12,
            pickup=date(2026, 8, 20),
            received=date(2026, 8, 24),
        )
        attached = ExtraLoadItem.objects.create(
            name="Berlin Patio Set",
            serial="FURN-12",
            customer_code="SMITH",
            category=ExtraLoadItem.Category.FURNITURE,
            load=load,
        )
        unassigned = ExtraLoadItem.objects.create(
            name="Unassigned Chairs",
            category=ExtraLoadItem.Category.FURNITURE,
        )

        response = self.client.get(reverse("extra_load_items_dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, attached.name)
        self.assertContains(response, "FURN-12")
        self.assertContains(response, "SMITH")
        self.assertContains(response, "Furniture")
        self.assertContains(response, "2026")
        self.assertContains(response, "12")
        self.assertContains(response, "Aug 20, 2026")
        self.assertContains(response, "Aug 24, 2026")
        self.assertContains(response, "Unassigned Chairs")
        self.assertEqual(response.context["item_count"], 2)
        self.assertEqual(response.context["unassigned_count"], 1)
        self.assertEqual(response.context["assigned_count"], 1)
        self.assertEqual(response.context["unassigned_rows"][0]["item"], unassigned)
        self.assertEqual(response.context["assigned_rows"][0]["item"], attached)
        self.assertContains(
            response, 'id="unassigned-items" class="accordion-collapse collapse show"'
        )
        self.assertContains(
            response, 'id="assigned-items" class="accordion-collapse collapse"'
        )

    @patch("delivery.views.assign_load_calendar_dates")
    def test_delivery_date_uses_stored_received_date_only(self, mock_assign):
        self.client.force_login(self.user)
        load = self._load(
            year=2026,
            number=7,
            pickup=date(2026, 8, 20),
        )
        ExtraLoadItem.objects.create(
            name="Adirondack Chairs",
            category=ExtraLoadItem.Category.FURNITURE,
            load=load,
        )

        response = self.client.get(reverse("extra_load_items_dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Adirondack Chairs")
        self.assertContains(response, "Aug 20, 2026")
        self.assertContains(response, "Not received")
        mock_assign.assert_not_called()

    def test_picker_shows_only_open_loads_and_refreshes_in_place(self):
        self.client.force_login(self.user)
        assigned_load = self._load(year=2026, number=8)
        item = ExtraLoadItem.objects.create(name="Patio Chairs", load=assigned_load)
        planned_load = self._load(year=2026, number=9, pickup=date(2026, 9, 1))
        received_load = self._load(
            year=2026,
            number=10,
            pickup=date(2026, 9, 2),
            received=date(2026, 9, 4),
        )

        response = self.client.get(reverse("extra_load_items_dashboard"))

        self.assertContains(response, 'id="extra-load-item-plan-modal"')
        self.assertContains(response, f'data-item-id="{item.id}"')
        self.assertContains(response, f'data-load-id="{planned_load.id}"')
        self.assertNotContains(response, f'data-load-id="{received_load.id}"')
        self.assertContains(response, 'id="extra-workspace"')
        self.assertContains(response, "js/extra_items.js")
        self.assertContains(response, f'data-load-id="{assigned_load.id}"')
        self.assertNotContains(response, "window.location.reload()")

    def test_assigns_item_to_planned_unreceived_load(self):
        self.client.force_login(self.user)
        item = ExtraLoadItem.objects.create(name="Patio Chairs")
        load = self._load(year=2026, number=11, pickup=date(2026, 9, 1))

        response = self.client.post(
            reverse("assign_extra_load_item", args=[item.id]),
            {"load_id": load.id},
        )

        self.assertEqual(response.status_code, 200)
        item.refresh_from_db()
        self.assertEqual(item.load, load)

    def test_cannot_assign_item_to_received_load_or_received_item(self):
        self.client.force_login(self.user)
        item = ExtraLoadItem.objects.create(name="Patio Chairs")
        received_load = self._load(
            year=2026,
            number=12,
            pickup=date(2026, 9, 1),
            received=date(2026, 9, 4),
        )

        response = self.client.post(
            reverse("assign_extra_load_item", args=[item.id]),
            {"load_id": received_load.id},
        )
        self.assertEqual(response.status_code, 404)

        item.received_quantity = 1
        item.save()
        planned_load = self._load(year=2026, number=13, pickup=date(2026, 9, 2))
        response = self.client.post(
            reverse("assign_extra_load_item", args=[item.id]),
            {"load_id": planned_load.id},
        )
        self.assertEqual(response.status_code, 400)

    def test_empty_groups_have_distinct_messages(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("extra_load_items_dashboard"))

        self.assertContains(response, "No unassigned Extra Load Items.")
        self.assertContains(response, "No assigned Extra Load Items.")
        self.assertEqual(response.context["item_count"], 0)

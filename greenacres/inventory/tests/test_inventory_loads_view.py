# file: inventory/tests/test_inventory_loads_view.py
from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from inventory.models import TruckLoad

User = get_user_model()


class InventoryLoadsViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="viewer", password="pw")
        self.client.force_login(self.user)

    def _load(self, num, year=2025, pickup=None, received=None):
        return TruckLoad.objects.create(
            year=year,
            load_number=num,
            pickup_date=pickup,
            received_date=received,
        )

    def test_default_shows_only_pickup_set_and_not_received(self):
        scheduled = self._load(num=1, pickup=date(2025, 8, 1))
        received = self._load(
            num=2, pickup=date(2025, 8, 2), received=date(2025, 8, 5)
        )
        resp = self.client.get(reverse("loads"))
        loads = list(resp.context["truck_loads"])
        self.assertIn(scheduled, loads)
        self.assertNotIn(received, loads)

    def test_scope_all_includes_scheduled_and_received(self):
        scheduled = self._load(num=1, pickup=date(2025, 8, 1))
        received = self._load(
            num=2, pickup=date(2025, 8, 2), received=date(2025, 8, 5)
        )
        resp = self.client.get(reverse("loads"), {"scope": "all"})
        loads = list(resp.context["truck_loads"])
        self.assertIn(scheduled, loads)
        self.assertIn(received, loads)

    def test_scope_received_includes_only_received_with_pickup_set(self):
        received = self._load(
            num=2, pickup=date(2025, 8, 1), received=date(2025, 8, 5)
        )
        scheduled = self._load(num=3, pickup=date(2025, 8, 10))
        resp = self.client.get(reverse("loads"), {"scope": "received"})
        loads = list(resp.context["truck_loads"])
        self.assertIn(received, loads)
        self.assertNotIn(scheduled, loads)


class DeliveryLoadListViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="viewer", password="pw")
        self.client.force_login(self.user)

    def _load(self, num, year=2025, pickup=None, received=None):
        return TruckLoad.objects.create(
            year=year,
            load_number=num,
            pickup_date=pickup,
            received_date=received,
        )

    def test_default_shows_only_pickup_set_and_not_received(self):
        scheduled = self._load(num=1, pickup=date(2025, 8, 1))
        received = self._load(
            num=2, pickup=date(2025, 8, 2), received=date(2025, 8, 5)
        )
        resp = self.client.get(reverse("load_list"))
        loads = list(resp.context["loads"])
        self.assertIn(scheduled, loads)
        self.assertNotIn(received, loads)

    def test_scope_all_and_received_require_pickup(self):
        scheduled = self._load(num=1, pickup=date(2025, 8, 1))
        received = self._load(
            num=2, pickup=date(2025, 8, 2), received=date(2025, 8, 5)
        )
        resp_all = self.client.get(reverse("load_list"), {"scope": "all"})
        self.assertIn(scheduled, list(resp_all.context["loads"]))
        self.assertIn(received, list(resp_all.context["loads"]))

        resp_recv = self.client.get(reverse("load_list"), {"scope": "received"})
        self.assertIn(received, list(resp_recv.context["loads"]))
        self.assertNotIn(scheduled, list(resp_recv.context["loads"]))

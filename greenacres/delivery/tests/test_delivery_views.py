from django.contrib.auth import get_user_model
from django.test import TestCase

from inventory.models import Shed

User = get_user_model()


class DeliveryLoadListViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="planner", password="pw")
        self.client.force_login(self.user)

    def _load(self, year=2025, num=1, pickup=None, received=None):
        return TruckLoad.objects.create(
            year=year,
            load_number=num,
            pickup_date=pickup,
            received_date=received,
        )

    def test_default_shows_scheduled_only_when_pickup_set(self):
        l_sched = self._load(num=1, pickup=date(2025, 8, 1), received=None)
        l_no_pickup = self._load(num=2, pickup=None, received=None)
        l_received = self._load(num=3, pickup=date(2025, 8, 2), received=date(2025, 8, 5))

        resp = self.client.get(reverse('load_list'))
        self.assertEqual(resp.status_code, 200)
        loads = list(resp.context['loads'])
        self.assertIn(l_sched, loads)
        self.assertNotIn(l_no_pickup, loads)
        self.assertNotIn(l_received, loads)

    def test_scope_all_and_received_require_pickup(self):
        l_ok = self._load(num=1, pickup=date(2025, 8, 1), received=None)
        l_bad = self._load(num=2, pickup=None, received=date(2025, 8, 5))
        l_recv = self._load(num=3, pickup=date(2025, 8, 1), received=date(2025, 8, 5))

        resp_all = self.client.get(reverse('load_list'), {"scope": "all"})
        self.assertIn(l_ok, list(resp_all.context['loads']))
        self.assertIn(l_recv, list(resp_all.context['loads']))
        self.assertNotIn(l_bad, list(resp_all.context['loads']))

        resp_recv = self.client.get(reverse('load_list'), {"scope": "received"})
        self.assertIn(l_recv, list(resp_recv.context['loads']))
        self.assertNotIn(l_ok, list(resp_recv.context['loads']))
        self.assertNotIn(l_bad, list(resp_recv.context['loads']))

    def test_year_filter(self):
        l2024 = self._load(year=2024, num=1, pickup=date(2024, 1, 1))
        l2025 = self._load(year=2025, num=1, pickup=date(2025, 1, 1))

        resp = self.client.get(reverse('load_list'), {"year": "2024", "scope": "all"})
        loads = list(resp.context['loads'])
        self.assertIn(l2024, loads)
        self.assertNotIn(l2025, loads)


class DeliveryReassignShedTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="planner", password="pw")
        self.client.force_login(self.user)
        self.load = TruckLoad.objects.create(year=2025, load_number=99, pickup_date=date(2025, 8, 20))
        # minimal valid shed
        self.shed = Shed.objects.create(
            serial="RS-001",
            customer_code=None,
            width='10',
            length='10',
            style='M',
            NED=False,
            siding_painted=True,
            siding_color='Black',
            trim_color='Black',
            shutter_color=None,
            door_color=None,
            roofing_color='DBla',
            door_location=None,
            status='ordd',
            load=None,
            notes=None,
            order_date=None,
            pickup_date=None,
        )

    def test_invalid_deck_returns_400(self):
        url = reverse('reassign_shed', args=[self.shed.serial, 'bogus'])
        resp = self.client.post(url)
        self.assertEqual(resp.status_code, 400)

    def test_assign_top_sets_deck_and_load(self):
        url = reverse('reassign_shed', args=[self.shed.serial, 'top'])
        # simulate referer that contains the load id as in the real UI
        referer = f"/delivery/loads/{self.load.id}/review/"
        resp = self.client.post(url, HTTP_REFERER=referer)
        self.assertEqual(resp.status_code, 200)

        self.shed.refresh_from_db()
        self.assertEqual(self.shed.planner_assigned_deck, 'top')
        self.assertEqual(self.shed.load_id, self.load.id)

    def test_unassign_clears_deck_and_load(self):
        # first assign
        self.shed.planner_assigned_deck = 'lower'
        self.shed.load = self.load
        self.shed.save()

        url = reverse('reassign_shed', args=[self.shed.serial, 'unassigned'])
        resp = self.client.post(url)
        self.assertEqual(resp.status_code, 200)

        self.shed.refresh_from_db()
        self.assertIsNone(self.shed.planner_assigned_deck)
        self.assertIsNone(self.shed.load)


# file: delivery/tests/test_delivery_load_list_extras.py
from datetime import date
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from inventory.models import TruckLoad


class DeliveryLoadListOrderingTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username="planner2", password="pw")
        self.client.force_login(self.user)

    def _load(self, year, num, pickup=None, received=None):
        return TruckLoad.objects.create(year=year, load_number=num, pickup_date=pickup, received_date=received)

    def test_ordering_newest_first(self):
        l1 = self._load(2024, 1, pickup=date(2024, 1, 1))
        l2 = self._load(2025, 2, pickup=date(2025, 1, 1))
        l3 = self._load(2025, 3, pickup=date(2025, 2, 1))
        resp = self.client.get(reverse('load_list'))
        loads = list(resp.context['loads'])
        self.assertEqual(loads, [l3, l2, l1])


class DeliveryLoadListOrderingTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username="planner2", password="pw")
        self.client.force_login(self.user)

    def _load(self, year, num, pickup=None, received=None):
        return TruckLoad.objects.create(year=year, load_number=num, pickup_date=pickup, received_date=received)

    def test_ordering_newest_first(self):
        l1 = self._load(2024, 1, pickup=date(2024, 1, 1))
        l2 = self._load(2025, 2, pickup=date(2025, 1, 1))
        l3 = self._load(2025, 3, pickup=date(2025, 2, 1))
        resp = self.client.get(reverse('load_list'))
        loads = list(resp.context['loads'])
        self.assertEqual(loads, [l3, l2, l1])

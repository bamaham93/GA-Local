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
        received = self._load(num=2, pickup=date(2025, 8, 2), received=date(2025, 8, 5))
        resp = self.client.get(reverse("loads"))
        loads = list(resp.context["truck_loads"])
        self.assertIn(scheduled, loads)
        self.assertNotIn(received, loads)

    def test_scope_all_includes_scheduled_and_received(self):
        scheduled = self._load(num=1, pickup=date(2025, 8, 1))
        received = self._load(num=2, pickup=date(2025, 8, 2), received=date(2025, 8, 5))
        resp = self.client.get(reverse("loads"), {"scope": "all"})
        loads = list(resp.context["truck_loads"])
        self.assertIn(scheduled, loads)
        self.assertIn(received, loads)

    def test_scope_received_includes_only_received_with_pickup_set(self):
        received = self._load(num=2, pickup=date(2025, 8, 1), received=date(2025, 8, 5))
        scheduled = self._load(num=3, pickup=date(2025, 8, 10))
        resp = self.client.get(reverse("loads"), {"scope": "received"})
        loads = list(resp.context["truck_loads"])
        self.assertIn(received, loads)
        self.assertNotIn(scheduled, loads)

    def test_load_header_links_to_review_page(self):
        load = self._load(num=7, pickup=date(2025, 8, 1))

        resp = self.client.get(reverse("loads"))
        self.assertContains(resp, reverse("review_load", args=[load.id]))
        self.assertContains(resp, f">{load.year} Load {load.load_number}<", html=False)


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
        received = self._load(num=2, pickup=date(2025, 8, 2), received=date(2025, 8, 5))
        resp = self.client.get(reverse("loads"))
        loads = list(resp.context["truck_loads"])
        self.assertIn(scheduled, loads)
        self.assertNotIn(received, loads)

    def test_scope_all_and_received_require_pickup(self):
        scheduled = self._load(num=1, pickup=date(2025, 8, 1))
        received = self._load(num=2, pickup=date(2025, 8, 2), received=date(2025, 8, 5))
        resp_all = self.client.get(reverse("loads"), {"scope": "all"})
        self.assertIn(scheduled, list(resp_all.context["truck_loads"]))
        self.assertIn(received, list(resp_all.context["truck_loads"]))

        resp_recv = self.client.get(reverse("loads"), {"scope": "received"})
        self.assertIn(received, list(resp_recv.context["truck_loads"]))
        self.assertNotIn(scheduled, list(resp_recv.context["truck_loads"]))

class InventoryLoadsViewExtraCargoTests(TestCase):
    def setUp(self):
        from inventory.models import Shed

        self.user = User.objects.create_user(username="viewer2", password="pw")
        self.client.force_login(self.user)
        self.load = TruckLoad.objects.create(year=2025, load_number=9, pickup_date=date(2025, 8, 1))
        self.container_shed = Shed.objects.create(
            serial="CONTA9001",
            width="12",
            length="20",
            style=Shed.Style.CLASSIC,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
            status=Shed.Status.ORDERED,
            load=self.load,
        )

    def test_load_header_includes_on_deck_extra_items_and_parts(self):
        from inventory.models import ExtraLoadItem, ShedShipmentPart

        shed_part_parent = self.container_shed
        ExtraLoadItem.objects.create(name="Patio Furniture", serial="FURN900", width="10", length="12", load=self.load)
        ShedShipmentPart.objects.create(shed=shed_part_parent, part_name="Half-A", width="12", length="18", load=self.load)

        resp = self.client.get(reverse("loads"))
        self.assertEqual(resp.status_code, 200)
        load_obj = next(l for l in resp.context["truck_loads"] if l.id == self.load.id)
        self.assertIn("12 wide", load_obj.elk_calendar_header)
        self.assertIn("50 ft", load_obj.elk_calendar_header)

    def test_contained_extra_items_and_parts_do_not_change_header_footprint(self):
        from inventory.models import ExtraLoadItem, ShedShipmentPart

        contained_item = ExtraLoadItem.objects.create(name="Boxed Chairs", serial="FURN901", width="12", length="40", load=self.load)
        contained_item.contained_in_sheds.add(self.container_shed)

        contained_part = ShedShipmentPart.objects.create(
            shed=self.container_shed,
            part_name="Half-B",
            width="12",
            length="18",
            load=self.load,
        )
        contained_part.contained_in_sheds.add(self.container_shed)

        resp = self.client.get(reverse("loads"))
        self.assertEqual(resp.status_code, 200)
        load_obj = next(l for l in resp.context["truck_loads"] if l.id == self.load.id)
        self.assertIn("12 wide", load_obj.elk_calendar_header)
        self.assertIn("20 ft", load_obj.elk_calendar_header)

"""Receiving ends the same way whatever order it is done in, and doing it twice changes nothing."""

from datetime import timedelta
from itertools import permutations

from delivery.models import LogisticsLane
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from inventory.models import Shed, ShedStatusLog, TruckLoad

ORDERED, TO_ORDER = Shed.Status.ORDERED, Shed.Status.TO_ORDER
INVENTORY, SOLD = Shed.Status.INVENTORY, Shed.Status.SOLD


class ReceiveAnyOrderTests(TestCase):
    number = 0

    def setUp(self):
        self.client.force_login(get_user_model().objects.create_user("receiver"))

    def make(self, *statuses, pickup=True):
        type(self).number += 1
        load = TruckLoad.objects.create(
            year=2026,
            load_number=self.number,
            pickup_date=timezone.localdate() - timedelta(days=2) if pickup else None,
        )
        sheds = [
            Shed.objects.create(
                serial=f"R{self.number}-{i}",
                width="10",
                length="12",
                style="AFram",
                status=status,
                customer_code="GAGA" if i % 2 else "SMITH",
                load=load,
            )
            for i, status in enumerate(statuses)
        ]
        return load, sheds

    def receive(self, item):
        name = "receive_load" if isinstance(item, TruckLoad) else "receive_shed"
        return self.client.post(reverse(name, args=[item.pk]))

    def closed(self, load):
        load.refresh_from_db()
        return load.received_date is not None

    def change(self, shed, status):
        shed = Shed.objects.get(pk=shed.pk)
        shed.status = status
        shed.save()

    def test_every_order_of_receiving_ends_the_same(self):
        ends = set()
        for order in permutations(range(4)):  # three sheds, and the load itself
            load, sheds = self.make(ORDERED, ORDERED, TO_ORDER)
            for step in order:
                self.receive(load if step == 3 else sheds[step])
            self.receive(load)
            ends.add(
                (
                    self.closed(load),
                    load.received_date,
                    tuple(load.shed_set.order_by("pk").values_list("status", flat=True)),
                    ShedStatusLog.objects.filter(shed__load=load).count(),
                )
            )
        self.assertEqual(
            ends, {(True, timezone.localdate(), (SOLD, INVENTORY, SOLD), 3)}
        )

    def test_a_load_stays_open_while_a_shed_is_still_to_order(self):
        load, (ordered, waiting) = self.make(ORDERED, TO_ORDER)
        self.receive(ordered)
        self.assertFalse(self.closed(load))
        self.receive(load)
        self.assertTrue(self.closed(load))
        waiting.refresh_from_db()
        self.assertEqual(waiting.status, INVENTORY)

    def test_a_shed_waiting_inside_another_keeps_the_load_open(self):
        load, (outer, inner) = self.make(ORDERED, TO_ORDER)
        Shed.objects.filter(pk=inner.pk).update(load=None, contained_in_shed=outer)
        self.receive(outer)
        self.assertFalse(self.closed(load))
        self.receive(load)
        inner.refresh_from_db()
        self.assertEqual(inner.status, INVENTORY)

    def test_changing_status_by_hand_in_either_order_closes_the_load(self):
        for flip in (False, True):
            load, (ordered, waiting) = self.make(ORDERED, TO_ORDER)
            steps = [(ordered, SOLD), (waiting, INVENTORY)]
            for shed, status in reversed(steps) if flip else steps:
                self.change(shed, status)
            self.assertTrue(self.closed(load), f"flipped: {flip}")

    def test_putting_a_shed_back_is_not_receiving_it(self):
        for status in (TO_ORDER, Shed.Status.WISH_LIST):
            load, (shed,) = self.make(ORDERED)
            self.change(shed, status)
            self.assertFalse(self.closed(load), status)

    def test_repeating_changes_nothing(self):
        load, sheds = self.make(ORDERED, TO_ORDER)
        for _ in range(3):
            self.receive(load)
            self.receive(sheds[0])
        self.assertEqual(ShedStatusLog.objects.filter(shed__load=load).count(), 2)

    def test_both_ways_clear_the_trucks_last_place(self):
        lane = LogisticsLane.objects.create(
            label="Test road",
            start_location_key="store:1",
            end_location_key="store:2",
            sequence=1,
        )
        for one_at_a_time in (True, False):
            load, sheds = self.make(ORDERED)
            TruckLoad.objects.filter(pk=load.pk).update(current_lane=lane)
            self.receive(sheds[0] if one_at_a_time else load)
            self.assertTrue(self.closed(load))
            self.assertIsNone(load.current_lane, f"one at a time: {one_at_a_time}")

    def test_no_pickup_date(self):
        load, (shed,) = self.make(ORDERED, pickup=False)
        self.assertEqual(self.receive(shed).status_code, 302)
        shed.refresh_from_db()
        self.assertEqual(shed.status, SOLD)
        self.assertEqual(self.receive(load).status_code, 302)
        self.assertFalse(self.closed(load))
        TruckLoad.objects.filter(pk=load.pk).update(pickup_date=timezone.localdate())
        self.receive(load)
        self.assertTrue(self.closed(load))

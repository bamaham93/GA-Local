# inventory/tests/test_receive_shed.py
from datetime import date

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from inventory.models import Shed, TruckLoad, ShedStatusLog


class ReceiveShedViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        # A simple user we can log in as for all tests
        cls.user = User.objects.create_user(username="tester", password="x")

    def setUp(self):
        self.client.force_login(self.user)

    # ---------- helpers ----------
    def make_shed(self, **overrides) -> Shed:
        """Create a minimal valid Shed with your enums/required fields."""
        defaults = dict(
            serial="TST123",
            customer_code="GAGA",
            width=Shed.Width.W10,
            length=Shed.Length.L16,
            style=Shed.Style.MONTEREY,
            siding_painted=True,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.DUAL_BLACK,
            status=Shed.Status.ORDERED,
        )
        defaults.update(overrides)
        return Shed.objects.create(**defaults)

    def post_receive(self, serial: str):
        """POST to the receive endpoint, include a referer so the view can redirect."""
        url = reverse("receive_shed", kwargs={"serial_number": serial})
        return self.client.post(url, HTTP_REFERER=reverse("wishlist"))

    # ---------- tests ----------
    def test_gaga_routes_to_inventory_and_logs(self):
        shed = self.make_shed(
            serial="INV001", customer_code="  gAgA  "
        )  # whitespace + case-insensitive

        resp = self.post_receive(shed.serial)
        self.assertIn(resp.status_code, (301, 302))

        shed.refresh_from_db()
        self.assertEqual(shed.status, Shed.Status.INVENTORY)

        log = ShedStatusLog.objects.filter(shed=shed).latest("timestamp")
        self.assertEqual(log.old_status, Shed.Status.ORDERED)
        self.assertEqual(log.new_status, Shed.Status.INVENTORY)
        self.assertEqual(log.changed_by, self.user)

    def test_non_gaga_routes_to_sold_and_logs(self):
        shed = self.make_shed(serial="SOLD001", customer_code="ACME")

        self.post_receive(shed.serial)
        shed.refresh_from_db()
        self.assertEqual(shed.status, Shed.Status.SOLD)

        log = ShedStatusLog.objects.filter(shed=shed).latest("timestamp")
        self.assertEqual(log.old_status, Shed.Status.ORDERED)
        self.assertEqual(log.new_status, Shed.Status.SOLD)

    def test_blank_customer_code_routes_to_sold(self):
        shed = self.make_shed(serial="SOLD002", customer_code=None)

        self.post_receive(shed.serial)
        shed.refresh_from_db()
        self.assertEqual(shed.status, Shed.Status.SOLD)

    def test_idempotent_when_not_receivable_no_log_created(self):
        """If the shed is already non-receivable (e.g., in Inventory), do nothing and don't log."""
        shed = self.make_shed(
            serial="ALREADYINV", status=Shed.Status.INVENTORY, customer_code="GAGA"
        )
        before = ShedStatusLog.objects.filter(shed=shed).count()

        resp = self.post_receive(shed.serial)
        self.assertIn(resp.status_code, (301, 302))

        shed.refresh_from_db()
        after = ShedStatusLog.objects.filter(shed=shed).count()
        self.assertEqual(shed.status, Shed.Status.INVENTORY)
        self.assertEqual(after, before)

    def test_to_order_is_not_receivable(self):
        """Matches the current view behavior: only ORDERED is receivable right now."""
        shed = self.make_shed(
            serial="TOORD01", status=Shed.Status.TO_ORDER, customer_code="GAGA"
        )
        before_status = shed.status

        self.post_receive(shed.serial)
        shed.refresh_from_db()
        self.assertEqual(shed.status, before_status)  # unchanged
        self.assertFalse(ShedStatusLog.objects.filter(shed=shed).exists())

    def test_marks_truckload_received_when_last_shed_is_done(self):
        load = TruckLoad.objects.create(
            year=2025, load_number=1, pickup_date=date.today()
        )
        # Only one outstanding shed on this load
        shed = self.make_shed(
            serial="LOAD001",
            customer_code="ACME",
            status=Shed.Status.ORDERED,
            load=load,
        )

        self.assertIsNone(load.received_date)

        self.post_receive(shed.serial)
        shed.refresh_from_db()
        load.refresh_from_db()

        self.assertEqual(shed.status, Shed.Status.SOLD)
        self.assertIsNotNone(
            load.received_date
        )  # set when last outstanding shed got received

    def test_does_not_mark_load_received_if_others_outstanding(self):
        load = TruckLoad.objects.create(
            year=2025, load_number=2, pickup_date=date.today()
        )
        # Two sheds; after receiving one, the other is still ORDERED → load not marked received
        s1 = self.make_shed(
            serial="LOAD002A",
            customer_code="GAGA",
            status=Shed.Status.ORDERED,
            load=load,
        )
        _s2 = self.make_shed(
            serial="LOAD002B",
            customer_code="ACME",
            status=Shed.Status.ORDERED,
            load=load,
        )

        self.post_receive(s1.serial)
        load.refresh_from_db()
        self.assertIsNone(load.received_date)

# inventory/tests/test_status_logging.py
"""
Regression tests for shed status-change audit logging via ShedStatusLog.

These tests guard against the logging being silently broken during hook
or signal refactors.  Every path that mutates Shed.status must produce
a ShedStatusLog row with the correct old/new statuses and the right user.
"""

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from inventory.models import Shed, ShedStatusLog


# ---------------------------------------------------------------------------
# Shared shed factory
# ---------------------------------------------------------------------------


def _make_shed(**overrides) -> Shed:
    defaults = dict(
        serial="TST001",
        customer_code="GAGA",
        width=Shed.Width.W10,
        length=Shed.Length.L16,
        style=Shed.Style.MONTEREY,
        siding_painted=True,
        siding_color=Shed.Color.WHITE,
        trim_color=Shed.Color.BLACK,
        roofing_color=Shed.RoofingColor.DUAL_BLACK,
        status=Shed.Status.INVENTORY,
    )
    defaults.update(overrides)
    return Shed.objects.create(**defaults)


# ---------------------------------------------------------------------------
# Unit tests — model-level hook
# ---------------------------------------------------------------------------


class ShedStatusLogModelTests(TestCase):
    """
    Directly exercises the _log_status_change lifecycle hook so it is
    tested independently of any view layer.
    """

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="tester", password="x")

    def test_status_change_creates_log_entry(self):
        """Changing status and saving produces exactly one ShedStatusLog row."""
        shed = _make_shed(serial="LOG001", status=Shed.Status.INVENTORY)

        shed.status = Shed.Status.SOLD
        shed._status_changed_by = self.user
        shed.save()

        logs = ShedStatusLog.objects.filter(shed=shed)
        self.assertEqual(logs.count(), 1)
        log = logs.first()
        self.assertEqual(log.old_status, Shed.Status.INVENTORY)
        self.assertEqual(log.new_status, Shed.Status.SOLD)
        self.assertEqual(log.changed_by, self.user)

    def test_no_log_when_status_unchanged(self):
        """Re-saving a shed without touching status must not create a log."""
        shed = _make_shed(serial="LOG002", status=Shed.Status.INVENTORY)
        before = ShedStatusLog.objects.filter(shed=shed).count()

        shed.serial = "LOG002-UPD"
        shed.save()

        after = ShedStatusLog.objects.filter(shed=shed).count()
        self.assertEqual(before, after)

    def test_no_log_on_creation(self):
        """Creating a shed with any status must not produce a log row."""
        shed = _make_shed(serial="LOG003", status=Shed.Status.SOLD)
        self.assertFalse(ShedStatusLog.objects.filter(shed=shed).exists())

    def test_sold_to_inventory_reverse_transition_logs(self):
        """SOLD → INVENTORY also produces a log (regression: reverse transitions)."""
        shed = _make_shed(serial="LOG004", status=Shed.Status.SOLD)

        shed.status = Shed.Status.INVENTORY
        shed._status_changed_by = self.user
        shed.save()

        log = ShedStatusLog.objects.filter(shed=shed).latest("timestamp")
        self.assertEqual(log.old_status, Shed.Status.SOLD)
        self.assertEqual(log.new_status, Shed.Status.INVENTORY)

    def test_changed_by_is_none_when_not_set(self):
        """If _status_changed_by is not set, changed_by in the log is NULL."""
        shed = _make_shed(serial="LOG005", status=Shed.Status.INVENTORY)

        shed.status = Shed.Status.SOLD
        # deliberately omit shed._status_changed_by
        shed.save()

        log = ShedStatusLog.objects.filter(shed=shed).latest("timestamp")
        self.assertIsNone(log.changed_by)

    def test_update_fields_status_creates_log(self):
        """save(update_fields=['status']) must still trigger the log hook."""
        shed = _make_shed(serial="LOG006", status=Shed.Status.INVENTORY)

        shed.status = Shed.Status.SOLD
        shed._status_changed_by = self.user
        shed.save(update_fields=["status"])

        log = ShedStatusLog.objects.filter(shed=shed).latest("timestamp")
        self.assertEqual(log.old_status, Shed.Status.INVENTORY)
        self.assertEqual(log.new_status, Shed.Status.SOLD)


# ---------------------------------------------------------------------------
# View-level regression tests
# ---------------------------------------------------------------------------


class SellShedStatusLogTests(TestCase):
    """sell_shed view must produce a ShedStatusLog row."""

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="seller", password="x")

    def setUp(self):
        self.client.force_login(self.user)
        self.shed = _make_shed(serial="SELL01", status=Shed.Status.INVENTORY)

    def test_sell_shed_creates_status_log(self):
        self.client.post(
            reverse("sell_shed", args=[self.shed.pk]),
            {"customer_code": "CUST01"},
        )

        log = ShedStatusLog.objects.filter(shed=self.shed).latest("timestamp")
        self.assertEqual(log.old_status, Shed.Status.INVENTORY)
        self.assertEqual(log.new_status, Shed.Status.SOLD)
        self.assertEqual(log.changed_by, self.user)

    def test_sell_shed_invalid_form_does_not_create_log(self):
        """A rejected form must leave the log untouched."""
        before = ShedStatusLog.objects.filter(shed=self.shed).count()

        self.client.post(
            reverse("sell_shed", args=[self.shed.pk]),
            {"customer_code": ""},  # invalid — required field
        )

        after = ShedStatusLog.objects.filter(shed=self.shed).count()
        self.assertEqual(before, after)


class ToOrderStatusLogTests(TestCase):
    """to_order view must produce a ShedStatusLog row."""

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="orderer", password="x")

    def setUp(self):
        self.client.force_login(self.user)
        self.shed = _make_shed(serial="TORD01", status=Shed.Status.WISH_LIST)

    def test_to_order_creates_status_log(self):
        self.client.get(reverse("to_order", args=[self.shed.pk]))

        log = ShedStatusLog.objects.filter(shed=self.shed).latest("timestamp")
        self.assertEqual(log.old_status, Shed.Status.WISH_LIST)
        self.assertEqual(log.new_status, Shed.Status.TO_ORDER)
        self.assertEqual(log.changed_by, self.user)


class OrderedShedStatusLogTests(TestCase):
    """ordered_shed view must produce a ShedStatusLog row."""

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="orderer2", password="x")

    def setUp(self):
        self.client.force_login(self.user)
        self.shed = _make_shed(serial="ORD001", status=Shed.Status.TO_ORDER)

    def test_ordered_shed_creates_status_log(self):
        self.client.get(reverse("ordered_shed", args=[self.shed.pk]))

        log = ShedStatusLog.objects.filter(shed=self.shed).latest("timestamp")
        self.assertEqual(log.old_status, Shed.Status.TO_ORDER)
        self.assertEqual(log.new_status, Shed.Status.ORDERED)
        self.assertEqual(log.changed_by, self.user)

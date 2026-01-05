# inventory/tests/test_pickup_date_propagation.py
from datetime import date

from django.db import models as djm
from django.test import TestCase
from django.utils import timezone
from inventory.models import Shed, TruckLoad


def _placeholder_for_field(field: djm.Field):
    # Generic placeholder values for required primitives
    if isinstance(field, djm.CharField):
        base = (
            field.choices[0][0]
            if getattr(field, "choices", None)
            else field.name or "x"
        )
        return str(base)[: (field.max_length or 50)]
    if isinstance(
        field,
        (
            djm.IntegerField,
            djm.PositiveIntegerField,
            djm.SmallIntegerField,
            djm.PositiveSmallIntegerField,
            djm.BigIntegerField,
        ),
    ):
        return 1
    if isinstance(field, djm.BooleanField):
        return False
    if isinstance(field, djm.DateField) and not isinstance(field, djm.DateTimeField):
        return date.today()
    if isinstance(field, djm.DateTimeField):
        return timezone.now()
    if isinstance(field, djm.DecimalField):
        return 0
    # Leave others (FKs, etc.) to explicit handling below
    return None


def make_load(**overrides):
    """
    Create a TruckLoad with auto-filled required primitives so tests don’t fail
    on NOT NULL fields we haven’t seen yet. You can still override any field.
    """
    data = dict(overrides)

    # Known handy defaults (safe even if the field doesn’t exist)
    data.setdefault("year", date.today().year)
    data.setdefault("load_number", 1)

    # Auto-fill any other required, non-relational fields missing from data
    for f in TruckLoad._meta.get_fields():
        if not isinstance(f, djm.Field):
            continue
        if f.auto_created or f.primary_key:
            continue
        if f.name in data:
            continue
        # Skip relations here; most TruckLoad models don't require non-null FKs.
        if f.is_relation:
            continue
        if getattr(f, "null", False) is False and f.default is djm.NOT_PROVIDED:
            val = _placeholder_for_field(f)
            if val is not None:
                data[f.name] = val

    return TruckLoad.objects.create(**data)


def make_shed(**kw):
    """
    Helper to satisfy required Shed fields in your project.
    Adjust defaults if your Shed model has additional required fields.
    """
    defaults = {
        "serial": kw.pop("serial", "TESTSER"),
        "status": kw.pop("status", "ordd"),
        "siding_painted": kw.pop("siding_painted", True),
    }
    defaults.update(kw)
    return Shed.objects.create(**defaults)


class PickupDatePropagationTests(TestCase):
    def setUp(self):
        self.load = make_load()

        # Two sheds blank; one with its own custom date
        self.s1 = make_shed(serial="S1", load=self.load)
        self.s2 = make_shed(serial="S2", load=self.load, pickup_date=None)
        self.s3 = make_shed(
            serial="S3", load=self.load, pickup_date=date(2025, 10, 20)
        )  # custom

    def test_sets_pickup_date_on_blank_sheds_when_load_date_set(self):
        d = date(2025, 10, 25)
        self.load.pickup_date = d
        self.load.save()

        self.s1.refresh_from_db()
        self.s2.refresh_from_db()
        self.s3.refresh_from_db()

        self.assertEqual(self.s1.pickup_date, d)
        self.assertEqual(self.s2.pickup_date, d)
        # custom stays as-is
        self.assertEqual(self.s3.pickup_date, date(2025, 10, 20))

    def test_updates_sheds_equal_to_old_date_when_load_date_changes(self):
        d1 = date(2025, 10, 25)
        d2 = date(2025, 10, 30)

        # initial set & ensure all aligned
        self.load.pickup_date = d1
        self.load.save()

        # put s3 onto old date so it will follow on change
        self.s3.pickup_date = d1
        self.s3.save()

        # change the load date → sheds following old or blank move to new
        self.load.pickup_date = d2
        self.load.save()

        self.s1.refresh_from_db()
        self.s2.refresh_from_db()
        self.s3.refresh_from_db()

        self.assertEqual(self.s1.pickup_date, d2)
        self.assertEqual(self.s2.pickup_date, d2)
        self.assertEqual(self.s3.pickup_date, d2)

    def test_clearing_load_date_clears_only_matching_sheds(self):
        d1 = date(2025, 10, 25)
        self.load.pickup_date = d1
        self.load.save()

        # give s3 a different custom date that should be preserved
        self.s3.pickup_date = date(2025, 11, 1)
        self.s3.save()

        # clear on load → only sheds equal to old date should be cleared
        self.load.pickup_date = None
        self.load.save()

        self.s1.refresh_from_db()
        self.s2.refresh_from_db()
        self.s3.refresh_from_db()

        self.assertIsNone(self.s1.pickup_date)
        self.assertIsNone(self.s2.pickup_date)
        self.assertEqual(self.s3.pickup_date, date(2025, 11, 1))

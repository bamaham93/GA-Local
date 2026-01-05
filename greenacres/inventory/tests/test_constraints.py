# file: inventory/tests/test_constraints.py
from datetime import date

from django.db import IntegrityError, transaction
from django.test import TestCase, skipUnlessDBFeature

from inventory.models import TruckLoad, Shed


class TruckLoadConstraintsTests(TestCase):
    def test_unique_year_load_number(self):
        TruckLoad.objects.create(year=2025, load_number=1)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                TruckLoad.objects.create(year=2025, load_number=1)

    @skipUnlessDBFeature("supports_table_check_constraints")
    def test_received_requires_pickup_and_not_before(self):
        # received without pickup should fail
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                TruckLoad.objects.create(
                    year=2025,
                    load_number=2,
                    pickup_date=None,
                    received_date=date(2025, 8, 10),
                )
        # received before pickup should fail
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                TruckLoad.objects.create(
                    year=2025,
                    load_number=3,
                    pickup_date=date(2025, 8, 10),
                    received_date=date(2025, 8, 9),
                )
        # valid: pickup <= received
        TruckLoad.objects.create(
            year=2025,
            load_number=4,
            pickup_date=date(2025, 8, 10),
            received_date=date(2025, 8, 10),
        )

    def test_delete_truckload_sets_shed_load_null(self):
        tl = TruckLoad.objects.create(year=2025, load_number=5)
        s = Shed.objects.create(
            serial="X1",
            width="10",
            length="10",
            style="M",
            siding_painted=True,
            siding_color="Black",
            trim_color="Black",
            roofing_color="DBla",
            status="ordd",
            load=tl,
        )
        tl.delete()
        s.refresh_from_db()
        self.assertIsNone(s.load)

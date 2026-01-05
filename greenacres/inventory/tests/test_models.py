from datetime import date

from django.contrib.auth.models import User
from django.test import TestCase
from inventory.models import Shed, TruckLoad


class ShedModelTest(TestCase):
    def setUp(self):
        self.user1 = User.objects.create_user(
            username="reviewer1", first_name="Alice", last_name="Smith"
        )
        self.user2 = User.objects.create_user(
            username="reviewer2", first_name="Bob", last_name="Jones"
        )
        self.truck_load = TruckLoad.objects.create(year=2025, load_number=50)

        self.shed = Shed.objects.create(
            serial="LS123456",
            width="10",
            length="16",
            style="M",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status="inv",
            load=self.truck_load,
            order_date=date(2025, 7, 1),
            pickup_date=date(2025, 7, 15),
        )

    def test_str_method(self):
        self.assertEqual(str(self.shed), "LS123456")

    def test_review_initials(self):
        self.shed.reviewed_by_1 = self.user1
        self.shed.reviewed_by_2 = self.user2
        self.assertEqual(self.shed.reviewer_1_initials, "AS")
        self.assertEqual(self.shed.reviewer_2_initials, "BJ")

    def test_is_fully_reviewed(self):
        self.assertFalse(self.shed.is_fully_reviewed())
        self.shed.reviewed_by_1 = self.user1
        self.shed.reviewed_by_2 = self.user2
        self.assertTrue(self.shed.is_fully_reviewed())

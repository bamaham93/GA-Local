from django.test import TestCase
from django.contrib.auth import get_user_model
from inventory.models import Shed, ShedStatusLog

User = get_user_model()


class ShedStatusLogTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="tester", password="test123")

    def test_status_change_creates_log(self):
        shed = Shed.objects.create(
            serial="LS000001",
            status="wl",  # Wish List
            width="10",
            length="16",
            style="CC",  # Cape Cod
            siding_color="Whi",
            trim_color="Black",
            roofing_color="Black",
        )

        # Simulate a user-initiated status change
        shed._status_changed_by = self.user
        shed.status = "toord"  # To Order
        shed.save()

        log = ShedStatusLog.objects.get(shed=shed)

        self.assertEqual(log.old_status, "wl")
        self.assertEqual(log.new_status, "toord")
        self.assertEqual(log.changed_by, self.user)
        self.assertIsNotNone(log.timestamp)

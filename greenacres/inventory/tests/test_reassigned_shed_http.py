from django.test import TestCase


class ReassignShedHttpTests(TestCase):
    def test_get_not_allowed(self):
        resp = self.client.get(reverse("reassign_shed", args=["S1", "top"]))
        self.assertEqual(resp.status_code, 405)

    def test_missing_referer_returns_400(self):
        from datetime import date

        from django.contrib.auth import get_user_model
        from inventory.models import Shed, TruckLoad

        u = get_user_model().objects.create_user(username="p", password="p")
        self.client.force_login(u)
        TruckLoad.objects.create(year=2025, load_number=1, pickup_date=date(2025, 1, 1))
        Shed.objects.create(
            serial="S1",
            width="10",
            length="10",
            style="M",
            siding_painted=True,
            siding_color="Black",
            trim_color="Black",
            roofing_color="DBla",
            status="ordd",
        )
        resp = self.client.post(
            reverse("reassign_shed", args=["S1", "top"])
        )  # no HTTP_REFERER
        self.assertEqual(resp.status_code, 400)


from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from inventory.models import Shed, TruckLoad

User = get_user_model()


class ReassignShedHttpTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="planner", password="pw")
        self.client.force_login(self.user)
        self.load = TruckLoad.objects.create(
            year=2025, load_number=99, pickup_date=date(2025, 8, 20)
        )
        self.shed = Shed.objects.create(
            serial="RS-001",
            width="10",
            length="10",
            style="M",
            siding_painted=True,
            siding_color="Black",
            trim_color="Black",
            roofing_color="DBla",
            status="ordd",
        )

    def test_get_not_allowed(self):
        resp = self.client.get(reverse("reassign_shed", args=[self.shed.serial, "top"]))
        self.assertEqual(resp.status_code, 405)

    def test_invalid_deck_returns_400(self):
        resp = self.client.post(
            reverse("reassign_shed", args=[self.shed.serial, "bogus"])
        )
        self.assertEqual(resp.status_code, 400)

    def test_missing_referer_returns_400(self):
        resp = self.client.post(
            reverse("reassign_shed", args=[self.shed.serial, "top"])
        )  # no HTTP_REFERER
        self.assertEqual(resp.status_code, 400)

    def test_assign_top_sets_deck_and_load(self):
        url = reverse("reassign_shed", args=[self.shed.serial, "top"])
        referer = f"/delivery/loads/{self.load.id}/review/"
        resp = self.client.post(url, HTTP_REFERER=referer)
        self.assertEqual(resp.status_code, 200)
        self.shed.refresh_from_db()
        self.assertEqual(self.shed.planner_assigned_deck, "top")
        self.assertEqual(self.shed.load_id, self.load.id)

    def test_unassign_clears_deck_and_load(self):
        # prime state
        self.shed.planner_assigned_deck = "lower"
        self.shed.load = self.load
        self.shed.save()

        resp = self.client.post(
            reverse("reassign_shed", args=[self.shed.serial, "unassigned"])
        )
        self.assertEqual(resp.status_code, 200)
        self.shed.refresh_from_db()
        self.assertIsNone(self.shed.planner_assigned_deck)
        self.assertIsNone(self.shed.load)

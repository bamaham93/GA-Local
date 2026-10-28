from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from inventory.models import Shed, TruckLoad


User = get_user_model()


class ReviewTaskHubTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="reviewhub", password="pw")
        self.reviewer = User.objects.create_user(
            username="reviewer",
            password="pw",
            first_name="Alex",
            last_name="Reviewer",
        )
        self.second_reviewer = User.objects.create_user(
            username="reviewer2",
            password="pw",
            first_name="Sam",
            last_name="Approver",
        )
        self.client.force_login(self.user)

    def _shed(self, serial, status, *, review_state="needs_manager"):
        shed = Shed.objects.create(
            serial=serial,
            width=Shed.Width.W10,
            length=Shed.Length.L16,
            style=Shed.Style.MONTEREY,
            siding_painted=True,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.Color.BLACK,
            status=status,
        )
        if review_state in {"needs_sales", "approved"}:
            shed.reviewed_by_1 = self.reviewer
        if review_state == "approved":
            shed.reviewed_by_2 = self.second_reviewer
        if shed.reviewed_by_1_id or shed.reviewed_by_2_id:
            shed.save()
        return shed

    def test_wishlist_page_shows_review_hub_counts_and_row_chips(self):
        self._shed("WL-MGR", Shed.Status.WISH_LIST)
        self._shed("TO-SALES", Shed.Status.TO_ORDER, review_state="needs_sales")
        self._shed("ORD-APP", Shed.Status.ORDERED, review_state="approved")
        self._shed("INV-MGR", Shed.Status.INVENTORY)
        self._shed("SOLD-SALES", Shed.Status.SOLD, review_state="needs_sales")

        response = self.client.get(reverse("wishlist"))

        self.assertEqual(response.status_code, 200)
        hub = response.context["review_task_hub"]
        self.assertEqual(hub["totals"]["open"], 4)
        self.assertEqual(hub["totals"]["needs_manager"], 2)
        self.assertEqual(hub["totals"]["needs_sales"], 2)
        self.assertEqual(hub["totals"]["approved"], 1)
        self.assertContains(response, "Review Task Hub")
        self.assertContains(response, "Needs Manager Review")
        self.assertContains(response, "Needs Sales Review")
        self.assertContains(response, "Approved")
        self.assertContains(response, "WL-MGR")
        self.assertContains(response, "TO-SALES")
        self.assertContains(response, "ORD-APP")

    def test_review_filter_limits_wishlist_lifecycle_lists(self):
        self._shed("WL-MGR", Shed.Status.WISH_LIST)
        self._shed("TO-SALES", Shed.Status.TO_ORDER, review_state="needs_sales")
        self._shed("ORD-APP", Shed.Status.ORDERED, review_state="approved")

        response = self.client.get(
            reverse("wishlist"), {"review": "needs_manager"}
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context["review_task_hub"]["active_filter"], "needs_manager"
        )
        self.assertEqual(
            [shed.serial for shed in response.context["shed_list"]], ["WL-MGR"]
        )
        self.assertEqual(list(response.context["sheds_to_order"]), [])
        self.assertEqual(list(response.context["ordered_sheds"]), [])
        self.assertContains(response, "WL-MGR")

    def test_ordered_shed_row_shows_when_its_load_is_ordered(self):
        ordered_load = TruckLoad.objects.create(
            year=2025,
            load_number=1,
            pickup_date=date(2025, 1, 1),
            ordered=True,
        )
        shed = self._shed("ORD-LOAD", Shed.Status.ORDERED)
        shed.load = ordered_load
        shed.save(update_fields=["load"])

        response = self.client.get(reverse("wishlist"))

        self.assertContains(response, "ORD-LOAD")
        self.assertContains(response, "✓ Load ordered")

    def test_inventory_page_review_filter_and_chip(self):
        self._shed("INV-MGR", Shed.Status.INVENTORY)
        self._shed("INV-SALES", Shed.Status.INVENTORY, review_state="needs_sales")

        response = self.client.get(reverse("home"), {"review": "needs_sales"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [shed.serial for shed in response.context["shed_list"]], ["INV-SALES"]
        )
        self.assertContains(response, "INV-SALES")
        self.assertContains(response, "Needs Sales Review")

    def test_sold_page_review_filter_and_counts(self):
        self._shed("SOLD-MGR", Shed.Status.SOLD)
        self._shed("SOLD-APP", Shed.Status.SOLD, review_state="approved")

        response = self.client.get(reverse("sold_sheds"), {"review": "approved"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [shed.serial for shed in response.context["sheds"]], ["SOLD-APP"]
        )
        sold_stage = next(
            stage
            for stage in response.context["review_task_hub"]["stages"]
            if stage["key"] == "sold"
        )
        self.assertEqual(sold_stage["open"], 1)
        self.assertEqual(sold_stage["approved"], 1)
        self.assertContains(response, "SOLD-APP")
        self.assertContains(response, "Approved")

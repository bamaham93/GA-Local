from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from inventory.models import TruckLoad

User = get_user_model()


class ReviewLoadExtraItemEntryTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="deliveryviewer")
        self.client.force_login(self.user)
        self.load = TruckLoad.objects.create(year=2025, load_number=7)

    def test_review_load_includes_add_extra_load_item_link(self):
        response = self.client.get(reverse("review_load", args=[self.load.id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            f'{reverse("add_extra_load_item")}?load={self.load.id}&next='
            f'{reverse("review_load", args=[self.load.id])}',
            html=False,
        )
        self.assertContains(response, "Add Extra Load Item")

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from inventory.models import Shed


class ShedReviewViewTest(TestCase):
    def setUp(self):
        self.reviewer1 = User.objects.create_user(username="reviewer1", password="pass1", first_name="Alice",
                                                  last_name="Smith")
        self.reviewer2 = User.objects.create_user(username="reviewer2", password="pass2", first_name="Bob",
                                                  last_name="Jones")

        self.shed = Shed.objects.create(
            serial="LS000001",
            width="10",
            length="16",
            style="M",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status="inv",
        )

    def test_first_review_marks_correct_user(self):
        self.client.login(username="reviewer1", password="pass1")
        response = self.client.post(reverse("mark_shed_reviewed", args=[self.shed.serial]))
        self.shed.refresh_from_db()
        self.assertEqual(self.shed.reviewed_by_1, self.reviewer1)
        self.assertIsNotNone(self.shed.reviewed_at_1)

    def test_second_review_works_only_for_other_user(self):
        self.shed.reviewed_by_1 = self.reviewer1
        self.shed.save()

        self.client.login(username="reviewer2", password="pass2")
        response = self.client.post(reverse("mark_shed_reviewed", args=[self.shed.serial]))
        self.shed.refresh_from_db()
        self.assertEqual(self.shed.reviewed_by_2, self.reviewer2)
        self.assertIsNotNone(self.shed.reviewed_at_2)

    def test_same_user_cannot_review_twice(self):
        self.shed.reviewed_by_1 = self.reviewer1
        self.shed.save()
        self.client.login(username="reviewer1", password="pass1")
        response = self.client.post(reverse("mark_shed_reviewed", args=[self.shed.serial]))
        self.shed.refresh_from_db()
        self.assertIsNone(self.shed.reviewed_by_2)

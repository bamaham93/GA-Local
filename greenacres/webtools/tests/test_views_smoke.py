from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

User = get_user_model()


class WebtoolsAuxViewsSmokeTest(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(username="tester", password="pw")

    # -------- shed_calculations --------

    def test_shed_calculations_requires_login(self):
        resp = self.client.get(reverse("shed_calculations"))
        self.assertEqual(resp.status_code, 302)
        self.assertIn("?next=", resp["Location"])

    def test_shed_calculations_redirects_to_combined_calculator(self):
        self.client.force_login(self.user)
        resp = self.client.get(reverse("shed_calculations"))
        self.assertRedirects(resp, reverse("pos:delivery_calculator"))

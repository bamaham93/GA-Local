from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient


class LoginRequiredByDefaultTests(TestCase):
    def test_login_page_stays_public(self):
        response = self.client.get(reverse("login"))

        self.assertEqual(response.status_code, 200)

    def test_home_requires_login(self):
        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response["Location"])
        self.assertIn("next=/", response["Location"])

    def test_signup_requires_login(self):
        response = self.client.get(reverse("signup"))

        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response["Location"])

    def test_authenticated_user_can_reach_home(self):
        user = get_user_model().objects.create_user(username="user", password="pass")
        self.client.force_login(user)

        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)


class APIDefaultAuthenticationTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_api_list_requires_authentication(self):
        response = self.client.get("/api/truckloads/")

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_api_token_endpoint_stays_public(self):
        response = self.client.get("/api/auth/token/")

        self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

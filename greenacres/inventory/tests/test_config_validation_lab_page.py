from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse


User = get_user_model()


class ConfigValidationLabPageTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user(username="staff", password="pw", is_staff=True)
        self.non_staff = User.objects.create_user(username="user", password="pw", is_staff=False)

    @override_settings(ENABLE_CONFIG_VALIDATION_LAB=False)
    def test_staff_cannot_access_when_feature_disabled(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("config_validation_lab"))
        self.assertEqual(response.status_code, 404)

    @override_settings(ENABLE_CONFIG_VALIDATION_LAB=True)
    def test_non_staff_cannot_access_when_feature_enabled(self):
        self.client.force_login(self.non_staff)
        response = self.client.get(reverse("config_validation_lab"))
        self.assertEqual(response.status_code, 404)

    @override_settings(ENABLE_CONFIG_VALIDATION_LAB=True)
    def test_staff_can_access_when_feature_enabled(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("config_validation_lab"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Config Validation Lab")


class ConfigValidationLabNavbarTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user(username="staff_nav", password="pw", is_staff=True)
        self.non_staff = User.objects.create_user(username="user_nav", password="pw", is_staff=False)

    @override_settings(ENABLE_CONFIG_VALIDATION_LAB=True)
    def test_staff_sees_nav_link_when_feature_enabled(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("home"))
        self.assertContains(response, "Config Validation Lab")

    @override_settings(ENABLE_CONFIG_VALIDATION_LAB=False)
    def test_staff_does_not_see_nav_link_when_feature_disabled(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("home"))
        self.assertNotContains(response, "Config Validation Lab")

    @override_settings(ENABLE_CONFIG_VALIDATION_LAB=True)
    def test_non_staff_does_not_see_nav_link_when_feature_enabled(self):
        self.client.force_login(self.non_staff)
        response = self.client.get(reverse("home"))
        self.assertNotContains(response, "Config Validation Lab")

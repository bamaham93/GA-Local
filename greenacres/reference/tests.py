from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse

from .models import VendorLink


User = get_user_model()


class VendorLinksVisibilityTests(TestCase):
    def setUp(self):
        self.public_link = VendorLink.objects.create(
            name="Public Vendor",
            url="https://example.com/public",
        )
        self.management_link = VendorLink.objects.create(
            name="Management Vendor",
            url="https://example.com/management",
            management_only=True,
        )

    def test_non_management_user_does_not_see_management_only_links(self):
        user = User.objects.create_user(username="normal_user", password="pw")
        self.client.force_login(user)

        response = self.client.get(reverse("reference:vendor_links"))
        self.assertEqual(response.status_code, 200)

        vendors = list(response.context["vendors"])
        self.assertIn(self.public_link, vendors)
        self.assertNotIn(self.management_link, vendors)

    def test_management_user_sees_management_only_links(self):
        user = User.objects.create_user(username="manager", password="pw")
        management_group, _ = Group.objects.get_or_create(name="Management")
        user.groups.add(management_group)
        self.client.force_login(user)

        response = self.client.get(reverse("reference:vendor_links"))
        self.assertEqual(response.status_code, 200)

        vendors = list(response.context["vendors"])
        self.assertIn(self.public_link, vendors)
        self.assertIn(self.management_link, vendors)

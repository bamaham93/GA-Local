from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse

from leadtime.models import Manufacturer
from .models import VendorLink


User = get_user_model()


class ReferenceRedirectTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="reference-redirect", password="pw")
        self.client.force_login(self.user)

    def test_reference_index_redirects_to_wiki(self):
        response = self.client.get(reverse("reference:index"))

        self.assertRedirects(
            response,
            "/wiki/",
            status_code=301,
            fetch_redirect_response=False,
        )

    def test_reference_pages_redirect_to_migrated_wiki_pages(self):
        cases = [
            ("reference:crosscut_overview", "/wiki/crosscut/how-crosscut-works/"),
            ("reference:ebms", "/wiki/ebms/"),
        ]

        for url_name, expected_url in cases:
            with self.subTest(url_name=url_name):
                response = self.client.get(reverse(url_name))
                self.assertRedirects(
                    response,
                    expected_url,
                    status_code=301,
                    fetch_redirect_response=False,
                )


class VendorLinksPageTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="reference-user", password="pw")
        self.client.force_login(self.user)

    def test_vendor_links_page_renders_vendor_links(self):
        VendorLink.objects.create(
            name="Berlin Gardens",
            url="https://example.com/berlin",
            description="Outdoor furniture",
        )

        response = self.client.get(reverse("reference:vendor_links"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Vendor Links")
        self.assertContains(response, "Berlin Gardens")
        self.assertContains(response, "https://example.com/berlin")

    def test_vendor_links_page_hides_management_only_links_for_regular_users(self):
        VendorLink.objects.create(name="Public Vendor", url="https://example.com/public")
        VendorLink.objects.create(
            name="Management Vendor",
            url="https://example.com/management",
            management_only=True,
        )

        response = self.client.get(reverse("reference:vendor_links"))

        self.assertContains(response, "Public Vendor")
        self.assertNotContains(response, "Management Vendor")

    def test_vendor_links_page_shows_management_only_links_for_management_users(self):
        management_group = Group.objects.create(name="Management")
        self.user.groups.add(management_group)
        VendorLink.objects.create(
            name="Management Vendor",
            url="https://example.com/management",
            management_only=True,
        )

        response = self.client.get(reverse("reference:vendor_links"))

        self.assertContains(response, "Management Vendor")

    def test_vendor_links_page_hides_inactive_vendor_links(self):
        inactive = Manufacturer.objects.create(
            code="INACTLINK", name="Inactive Vendor", active=False
        )
        VendorLink.objects.create(
            name="Inactive Vendor Link",
            url="https://example.com/inactive",
            manufacturer=inactive,
        )

        response = self.client.get(reverse("reference:vendor_links"))

        self.assertNotContains(response, "Inactive Vendor Link")

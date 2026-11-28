"""
Tests for management-group server-side enforcement.

Covers:
- ``management_required`` decorator (function-based views).
- ``ManagementRequiredMixin`` (class-based views).
- ``get_nav_links_for_user`` link-filtering helper.
- Navbar rendering (management links shown/hidden based on role).
"""
from __future__ import annotations

from django.contrib.auth.models import AnonymousUser, Group, User
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.views import View

from stores.decorators import ManagementRequiredMixin, management_required
from stores.nav_links import NAV_LINKS, get_nav_links_for_user


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_management_group():
    group, _ = Group.objects.get_or_create(name="Management")
    return group


# ---------------------------------------------------------------------------
# management_required decorator — function-based views
# ---------------------------------------------------------------------------


class ManagementRequiredDecoratorTest(TestCase):
    def setUp(self):
        self.mgmt_group = _make_management_group()
        self.mgmt_user = User.objects.create_user(username="mgr", password="pw")
        self.mgmt_user.groups.add(self.mgmt_group)

        self.regular_user = User.objects.create_user(username="reg", password="pw")

    def test_management_user_gets_200(self):
        self.client.force_login(self.mgmt_user)
        response = self.client.get(reverse("management:dashboard"))
        self.assertEqual(response.status_code, 200)

    def test_non_management_user_gets_403(self):
        self.client.force_login(self.regular_user)
        response = self.client.get(reverse("management:dashboard"))
        self.assertEqual(response.status_code, 403)

    def test_anonymous_user_redirected_to_login(self):
        response = self.client.get(reverse("management:dashboard"))
        # Must redirect (302) rather than 200 or 403
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response["Location"])


# ---------------------------------------------------------------------------
# management_required decorator — unit-level (without Django test client)
# ---------------------------------------------------------------------------


class ManagementRequiredUnitTest(TestCase):
    """Test the decorator logic directly using RequestFactory."""

    def setUp(self):
        self.factory = RequestFactory()
        self.mgmt_group = _make_management_group()
        self.mgmt_user = User.objects.create_user(username="mgr2", password="pw")
        self.mgmt_user.groups.add(self.mgmt_group)
        self.regular_user = User.objects.create_user(username="reg2", password="pw")

        @management_required
        def dummy_view(request):
            from django.http import HttpResponse

            return HttpResponse("ok")

        self.view = dummy_view

    def test_management_user_passes(self):
        request = self.factory.get("/")
        request.user = self.mgmt_user
        response = self.view(request)
        self.assertEqual(response.status_code, 200)

    def test_regular_user_raises_403(self):
        from django.core.exceptions import PermissionDenied

        request = self.factory.get("/")
        request.user = self.regular_user
        with self.assertRaises(PermissionDenied):
            self.view(request)

    def test_anonymous_user_redirects(self):
        request = self.factory.get("/target/")
        request.user = AnonymousUser()
        response = self.view(request)
        self.assertEqual(response.status_code, 302)


# ---------------------------------------------------------------------------
# ManagementRequiredMixin — class-based views
# ---------------------------------------------------------------------------


class ManagementRequiredMixinTest(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.mgmt_group = _make_management_group()
        self.mgmt_user = User.objects.create_user(username="mgr3", password="pw")
        self.mgmt_user.groups.add(self.mgmt_group)
        self.regular_user = User.objects.create_user(username="reg3", password="pw")

        class DummyCBV(ManagementRequiredMixin, View):
            def get(self, request):
                from django.http import HttpResponse

                return HttpResponse("ok")

        self.view = DummyCBV.as_view()

    def test_management_user_passes(self):
        request = self.factory.get("/")
        request.user = self.mgmt_user
        response = self.view(request)
        self.assertEqual(response.status_code, 200)

    def test_regular_user_raises_403(self):
        from django.core.exceptions import PermissionDenied

        request = self.factory.get("/")
        request.user = self.regular_user
        with self.assertRaises(PermissionDenied):
            self.view(request)

    def test_anonymous_user_redirects(self):
        request = self.factory.get("/target/")
        request.user = AnonymousUser()
        response = self.view(request)
        self.assertEqual(response.status_code, 302)


# ---------------------------------------------------------------------------
# get_nav_links_for_user — link filtering
# ---------------------------------------------------------------------------


class GetNavLinksForUserTest(TestCase):
    def setUp(self):
        self.mgmt_group = _make_management_group()
        self.mgmt_user = User.objects.create_user(username="mgr4", password="pw")
        self.mgmt_user.groups.add(self.mgmt_group)
        self.admin_group = Group.objects.create(name="Admin")
        self.admin_user = User.objects.create_user(username="admin4", password="pw")
        self.admin_user.groups.add(self.admin_group)
        self.regular_user = User.objects.create_user(username="reg4", password="pw")

    def test_management_user_sees_management_only_links(self):
        links = get_nav_links_for_user(self.mgmt_user)
        management_only = [l for l in NAV_LINKS if l.get("management_only")]
        for link in management_only:
            self.assertIn(link, links)

    def test_regular_user_does_not_see_management_only_links(self):
        links = get_nav_links_for_user(self.regular_user)
        for link in links:
            self.assertFalse(link.get("management_only", False))

    def test_admin_user_sees_admin_or_management_links(self):
        links = get_nav_links_for_user(self.admin_user)
        restricted = [l for l in NAV_LINKS if l.get("admin_or_management_only")]
        for link in restricted:
            self.assertIn(link, links)

    def test_anonymous_user_does_not_see_management_only_links(self):
        links = get_nav_links_for_user(AnonymousUser())
        for link in links:
            self.assertFalse(link.get("management_only", False))

    def test_unrestricted_links_visible_to_all(self):
        """Links without an access restriction appear for all users."""
        open_links = [
            link
            for link in NAV_LINKS
            if not link.get("management_only")
            and not link.get("admin_or_management_only")
        ]
        for link in open_links:
            self.assertIn(link, get_nav_links_for_user(self.regular_user))
            self.assertIn(link, get_nav_links_for_user(self.mgmt_user))


# ---------------------------------------------------------------------------
# Navbar rendering — management links shown/hidden based on role
# ---------------------------------------------------------------------------


class NavbarManagementLinksTest(TestCase):
    """Verify the rendered navbar shows/hides management links correctly."""

    def setUp(self):
        self.mgmt_group = _make_management_group()
        self.mgmt_user = User.objects.create_user(
            username="mgr5", password="pw"
        )
        self.mgmt_user.groups.add(self.mgmt_group)
        self.regular_user = User.objects.create_user(
            username="reg5", password="pw"
        )

    def _get_home(self):
        """Fetch the home page (which includes the navbar) and return response."""
        return self.client.get(reverse("home"))

    def test_management_links_present_for_management_user(self):
        self.client.force_login(self.mgmt_user)
        response = self._get_home()
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        # The Management dropdown itself must appear
        self.assertIn("Management", content)
        # The dashboard link label must appear
        self.assertIn("Management Dashboard", content)

    def test_management_links_absent_for_non_management_user(self):
        self.client.force_login(self.regular_user)
        response = self._get_home()
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        # The Management Dashboard link must NOT appear
        self.assertNotIn("Management Dashboard", content)

    def test_management_links_absent_for_anonymous_user(self):
        # home redirects to login for anonymous; check a page that renders navbar
        response = self.client.get(reverse("home"), follow=True)
        content = response.content.decode()
        self.assertNotIn("Management Dashboard", content)

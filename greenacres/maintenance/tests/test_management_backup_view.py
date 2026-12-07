from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase, override_settings
from django.urls import reverse

from stores.helpers import MANAGEMENT_GROUP


User = get_user_model()

VIEW_PATH = "maintenance.views.send_sqlite_backup_email"


@override_settings(BACKUP_EMAIL_RECIPIENT="owner@greenacres.info")
class ManagementDatabaseBackupViewTests(TestCase):
    def setUp(self):
        self.url = reverse("maintenance:email_database_backup")
        self.dashboard_url = reverse("management:dashboard")
        self.management_group, _ = Group.objects.get_or_create(name=MANAGEMENT_GROUP)

    def _manager(self):
        user = User.objects.create_user(username="manager", password="password")
        user.groups.add(self.management_group)
        return user

    # -- access control -----------------------------------------------------

    def test_anonymous_user_is_redirected_to_login(self):
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertNotIn(self.dashboard_url, response["Location"])

    def test_logged_in_non_manager_is_forbidden(self):
        """A plain login must not be enough to export the whole database."""
        User.objects.create_user(username="staffer", password="password")
        self.client.login(username="staffer", password="password")

        response = self.client.post(self.url)

        self.assertEqual(response.status_code, 403)

    @patch(VIEW_PATH)
    def test_manager_may_send(self, send_email):
        send_email.return_value = (True, 1, "", {"size_bytes": 4096})
        self.client.force_login(self._manager())

        response = self.client.post(self.url)

        self.assertRedirects(response, self.dashboard_url)
        send_email.assert_called_once()

    def test_get_is_not_allowed(self):
        self.client.force_login(self._manager())
        self.assertEqual(self.client.get(self.url).status_code, 405)

    # -- recipients ---------------------------------------------------------

    @patch(VIEW_PATH)
    def test_sends_to_configured_address_when_no_extra_given(self, send_email):
        send_email.return_value = (True, 1, "", {"size_bytes": 4096})
        manager = self._manager()
        self.client.force_login(manager)

        self.client.post(self.url, {"additional_recipient": ""})

        send_email.assert_called_once_with(
            actor=manager,
            recipient=["owner@greenacres.info"],
        )

    @patch(VIEW_PATH)
    def test_additional_recipient_is_added_not_substituted(self, send_email):
        """The configured address always gets a copy."""
        send_email.return_value = (True, 1, "", {"size_bytes": 4096})
        manager = self._manager()
        self.client.force_login(manager)

        self.client.post(self.url, {"additional_recipient": "other@greenacres.info"})

        send_email.assert_called_once_with(
            actor=manager,
            recipient=["owner@greenacres.info", "other@greenacres.info"],
        )

    @patch(VIEW_PATH)
    def test_invalid_address_sends_nothing(self, send_email):
        self.client.force_login(self._manager())

        response = self.client.post(
            self.url, {"additional_recipient": "not-an-address"}
        )

        self.assertRedirects(response, self.dashboard_url)
        send_email.assert_not_called()

    @override_settings(BACKUP_EMAIL_RECIPIENT="")
    @patch(VIEW_PATH)
    def test_unconfigured_recipient_sends_nothing(self, send_email):
        self.client.force_login(self._manager())

        response = self.client.post(self.url)

        self.assertRedirects(response, self.dashboard_url)
        send_email.assert_not_called()

    # -- the card itself ----------------------------------------------------

    def test_dashboard_renders_the_backup_card(self):
        self.client.force_login(self._manager())

        response = self.client.get(self.dashboard_url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Database backup")
        self.assertContains(response, "owner@greenacres.info")
        self.assertContains(response, self.url)

    @override_settings(BACKUP_EMAIL_RECIPIENT="")
    def test_dashboard_card_explains_missing_configuration(self):
        self.client.force_login(self._manager())

        response = self.client.get(self.dashboard_url)

        self.assertContains(response, "No backup address is configured")
        self.assertNotContains(response, "Email a backup now")

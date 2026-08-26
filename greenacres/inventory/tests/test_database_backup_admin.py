from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse


User = get_user_model()


@override_settings(CROSSCUT_DISCOVERY_ENV="test")
class DatabaseBackupAdminTests(TestCase):
    def setUp(self):
        self.superuser = User.objects.create_superuser(
            username="admin",
            email="admin@example.com",
            password="password",
        )
        self.staff = User.objects.create_user(
            username="staff",
            email="staff@example.com",
            password="password",
            is_staff=True,
        )
        self.changelist_url = reverse(
            "admin:inventory_operationalemailattempt_changelist"
        )
        self.backup_url = reverse(
            "admin:inventory_operationalemailattempt_email_database_backup"
        )

    def test_changelist_shows_backup_button_to_superuser(self):
        self.client.force_login(self.superuser)

        response = self.client.get(self.changelist_url)

        self.assertContains(response, "Email DB backup")
        self.assertContains(response, self.backup_url)

    def test_backup_form_requires_superuser(self):
        self.client.force_login(self.staff)

        response = self.client.get(self.backup_url)

        self.assertEqual(response.status_code, 403)

    def test_get_backup_form_renders_recipient_field(self):
        self.client.force_login(self.superuser)

        response = self.client.get(self.backup_url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Email SQLite database backup")
        self.assertContains(response, 'name="recipient"')
        self.assertContains(response, "Email backup")

    @patch("inventory.admin.send_sqlite_backup_email")
    def test_post_valid_form_sends_backup_and_redirects(self, send_backup):
        send_backup.return_value = (
            True,
            1,
            "",
            {"size_bytes": 12345, "timestamp": "20260826-120000"},
        )
        self.client.force_login(self.superuser)

        response = self.client.post(
            self.backup_url,
            {"recipient": "backup@example.com"},
            follow=True,
        )

        self.assertRedirects(response, self.changelist_url)
        send_backup.assert_called_once_with(
            actor=self.superuser,
            recipient="backup@example.com",
        )
        self.assertContains(
            response,
            "SQLite database backup emailed to backup@example.com. "
            "Attachment: 12345 bytes.",
        )

    @patch("inventory.admin.send_sqlite_backup_email")
    def test_post_invalid_email_does_not_send_backup(self, send_backup):
        self.client.force_login(self.superuser)

        response = self.client.post(self.backup_url, {"recipient": "not-an-email"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Enter a valid email address")
        send_backup.assert_not_called()

    @patch("inventory.admin.send_sqlite_backup_email")
    def test_post_send_failure_stays_on_form_with_error(self, send_backup):
        send_backup.return_value = (
            False,
            0,
            "SMTP email failed: unavailable",
            {},
        )
        self.client.force_login(self.superuser)

        response = self.client.post(
            self.backup_url,
            {"recipient": "backup@example.com"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "SQLite database backup email failed: SMTP email failed: unavailable",
        )

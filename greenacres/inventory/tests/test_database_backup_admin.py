from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from inventory.models import NotificationDelivery, OperationalEmailAttempt, Shed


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
        self.notification_changelist_url = reverse(
            "admin:inventory_notificationdelivery_changelist"
        )
        self.ntfy_test_url = reverse(
            "admin:inventory_notificationdelivery_send_ntfy_test"
        )

    def _create_shed(self):
        return Shed.objects.create(
            serial="RESEND-SHED-1",
            width=Shed.Width.W10,
            length=Shed.Length.L16,
            style=Shed.Style.MONTEREY,
            siding_painted=True,
            status=Shed.Status.SOLD,
        )

    def _create_sold_email_attempt(self, *, status, shed=None):
        shed = shed or self._create_shed()
        return OperationalEmailAttempt.objects.create(
            log_label="CrossCut sold-shed SMTP email",
            status=status,
            subject=f"{shed.serial} {shed.get_style_display()} {shed.width}x{shed.length}",
            from_email="sender@greenacres.info",
            recipient="Jacob@greenacres.info",
            smtp_username="sender@greenacres.info",
            sent_count=1 if status == OperationalEmailAttempt.Status.SENT else 0,
            error="" if status == OperationalEmailAttempt.Status.SENT else "SMTP 535",
            details={"shed_id": shed.pk, "shed_serial": shed.serial},
        )

    def test_changelist_shows_backup_button_to_superuser(self):
        self.client.force_login(self.superuser)

        response = self.client.get(self.changelist_url)

        self.assertContains(response, "Email DB backup")
        self.assertContains(response, self.backup_url)

    def test_notification_changelist_shows_ntfy_test_button_to_superuser(self):
        self.client.force_login(self.superuser)

        response = self.client.get(self.notification_changelist_url)

        self.assertContains(response, "Send TEST ntfy")
        self.assertContains(response, self.ntfy_test_url)

    def test_changelist_shows_resend_for_sent_and_failed_sold_shed_attempts(self):
        sent_attempt = self._create_sold_email_attempt(
            status=OperationalEmailAttempt.Status.SENT
        )
        failed_attempt = self._create_sold_email_attempt(
            status=OperationalEmailAttempt.Status.FAILED
        )
        OperationalEmailAttempt.objects.create(
            log_label="SQLite database backup email",
            status=OperationalEmailAttempt.Status.FAILED,
            subject="CrossCut SQLite DB backup",
            recipient="backup@example.com",
            error="failed",
        )
        sent_url = reverse(
            "admin:inventory_operationalemailattempt_resend_sold_shed_email",
            args=[sent_attempt.pk],
        )
        failed_url = reverse(
            "admin:inventory_operationalemailattempt_resend_sold_shed_email",
            args=[failed_attempt.pk],
        )
        self.client.force_login(self.superuser)

        response = self.client.get(self.changelist_url)

        self.assertContains(response, sent_url)
        self.assertContains(response, failed_url)
        self.assertContains(response, "Resend", count=2)

    def test_changelist_can_resend_old_sold_shed_attempt_without_details(self):
        shed = self._create_shed()
        attempt = OperationalEmailAttempt.objects.create(
            log_label="CrossCut sold-shed SMTP email",
            status=OperationalEmailAttempt.Status.FAILED,
            subject=f"{shed.serial} {shed.get_style_display()} {shed.width}x{shed.length}",
            recipient="Jacob@greenacres.info",
            error="SMTP 535",
        )
        resend_url = reverse(
            "admin:inventory_operationalemailattempt_resend_sold_shed_email",
            args=[attempt.pk],
        )
        self.client.force_login(self.superuser)

        response = self.client.get(self.changelist_url)

        self.assertContains(response, resend_url)

    def test_resend_sold_shed_email_form_requires_superuser(self):
        attempt = self._create_sold_email_attempt(
            status=OperationalEmailAttempt.Status.FAILED
        )
        resend_url = reverse(
            "admin:inventory_operationalemailattempt_resend_sold_shed_email",
            args=[attempt.pk],
        )
        self.client.force_login(self.staff)

        response = self.client.get(resend_url)

        self.assertEqual(response.status_code, 403)

    def test_get_resend_sold_shed_email_form_renders_attempt(self):
        attempt = self._create_sold_email_attempt(
            status=OperationalEmailAttempt.Status.FAILED
        )
        resend_url = reverse(
            "admin:inventory_operationalemailattempt_resend_sold_shed_email",
            args=[attempt.pk],
        )
        self.client.force_login(self.superuser)

        response = self.client.get(resend_url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Resend sold-shed email")
        self.assertContains(response, "RESEND-SHED-1")
        self.assertContains(response, "SMTP 535")

    @patch("inventory.admin.resend_sold_shed_email_from_attempt")
    def test_post_resend_sold_shed_email_redirects_with_success(self, resend_email):
        attempt = self._create_sold_email_attempt(
            status=OperationalEmailAttempt.Status.SENT
        )
        resend_email.return_value = {
            "accepted": True,
            "target": "Jacob@greenacres.info",
            "message": "",
        }
        resend_url = reverse(
            "admin:inventory_operationalemailattempt_resend_sold_shed_email",
            args=[attempt.pk],
        )
        self.client.force_login(self.superuser)

        response = self.client.post(resend_url, follow=True)

        self.assertRedirects(response, self.changelist_url)
        resend_email.assert_called_once_with(attempt, user=self.superuser)
        self.assertContains(
            response,
            "Sold-shed email resent to Jacob@greenacres.info.",
        )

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

    def test_ntfy_test_form_requires_superuser(self):
        self.client.force_login(self.staff)

        response = self.client.get(self.ntfy_test_url)

        self.assertEqual(response.status_code, 403)

    @patch("inventory.admin.send_sold_shed_ntfy_test")
    def test_get_ntfy_test_form_does_not_send(self, send_ntfy_test):
        self.client.force_login(self.superuser)

        response = self.client.get(self.ntfy_test_url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Send TEST ntfy notification")
        self.assertContains(response, "No shed records are")
        send_ntfy_test.assert_not_called()

    @patch("inventory.admin.send_sold_shed_ntfy_test")
    def test_post_ntfy_test_sends_once_and_redirects(self, send_ntfy_test):
        send_ntfy_test.return_value = NotificationDelivery(
            event_type=NotificationDelivery.EventType.SHED_SOLD,
            channel=NotificationDelivery.Channel.NTFY,
            status=NotificationDelivery.Status.SENT,
            target="crosscut_shed_notify_test",
        )
        self.client.force_login(self.superuser)

        response = self.client.post(self.ntfy_test_url, follow=True)

        self.assertRedirects(response, self.notification_changelist_url)
        send_ntfy_test.assert_called_once_with()
        self.assertContains(
            response,
            "TEST ntfy notification sent to crosscut_shed_notify_test.",
        )

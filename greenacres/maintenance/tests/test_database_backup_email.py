import tempfile
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.mail import get_connection as django_get_connection
from django.test import TestCase, override_settings

from inventory.models import OperationalEmailAttempt
from maintenance.services import LOG_LABEL, send_sqlite_backup_email


User = get_user_model()


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    CROSSCUT_DISCOVERY_ENV="test",
)
class DatabaseBackupEmailServiceTests(TestCase):
    def setUp(self):
        self.actor = User.objects.create_superuser(
            username="admin",
            email="admin@example.com",
            password="password",
        )
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)

    def _backup_artifact(self):
        path = Path(self.temp_dir.name) / "greenacres-20260826-120000.sqlite3.gz"
        path.write_bytes(b"compressed sqlite backup")
        return {
            "path": str(path),
            "size_bytes": path.stat().st_size,
            "timestamp": "20260826-120000",
        }

    @patch("maintenance.services.get_connection")
    @patch("maintenance.services.resolve_operational_smtp_sender")
    @patch("maintenance.services.create_sqlite_backup_artifact")
    def test_sends_backup_attachment_and_records_attempt(
        self, create_artifact, resolve_sender, get_connection
    ):
        metadata = self._backup_artifact()
        create_artifact.return_value = metadata
        get_connection.side_effect = django_get_connection
        resolve_sender.return_value = {
            "configured": True,
            "from_email": "admin@greenacres.info",
            "smtp_username": "admin@greenacres.info",
            "smtp_password": "app-password",
            "sender_source": "user",
        }

        accepted, sent_count, error_message, result = send_sqlite_backup_email(
            actor=self.actor,
            recipient="backup@example.com",
        )

        self.assertTrue(accepted)
        self.assertEqual(sent_count, 1)
        self.assertEqual(error_message, "")
        self.assertEqual(result, metadata)
        get_connection.assert_called_once_with(
            username="admin@greenacres.info",
            password="app-password",
            fail_silently=False,
        )
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ["backup@example.com"])
        self.assertEqual(message.from_email, "admin@greenacres.info")
        self.assertEqual(
            message.attachments[0][0], "greenacres-20260826-120000.sqlite3.gz"
        )
        self.assertEqual(message.attachments[0][1], b"compressed sqlite backup")
        self.assertEqual(message.attachments[0][2], "application/gzip")

        attempt = OperationalEmailAttempt.objects.get(log_label=LOG_LABEL)
        self.assertEqual(attempt.status, OperationalEmailAttempt.Status.SENT)
        self.assertEqual(attempt.recipient, "backup@example.com")
        self.assertEqual(attempt.details["size_bytes"], metadata["size_bytes"])

    @patch("maintenance.services.resolve_operational_smtp_sender")
    @patch("maintenance.services.create_sqlite_backup_artifact")
    def test_missing_smtp_credential_records_failure_without_backup(
        self, create_artifact, resolve_sender
    ):
        resolve_sender.return_value = {
            "configured": False,
            "error": "No global SMTP fallback user is configured in Django Admin.",
            "sender_source": "global",
        }

        accepted, sent_count, error_message, result = send_sqlite_backup_email(
            actor=self.actor,
            recipient="backup@example.com",
        )

        self.assertFalse(accepted)
        self.assertEqual(sent_count, 0)
        self.assertIn("No global SMTP fallback user", error_message)
        self.assertEqual(result, {})
        self.assertEqual(mail.outbox, [])
        create_artifact.assert_not_called()

        attempt = OperationalEmailAttempt.objects.get(log_label=LOG_LABEL)
        self.assertEqual(attempt.status, OperationalEmailAttempt.Status.FAILED)
        self.assertEqual(attempt.recipient, "backup@example.com")
        self.assertEqual(
            attempt.details["error_type"], "CredentialConfigurationError"
        )

    @override_settings(
        EMAIL_HOST_USER="settings-user@greenacres.info",
        EMAIL_HOST_PASSWORD="account-password",
        DEFAULT_FROM_EMAIL="settings-user@greenacres.info",
    )
    @patch("maintenance.services.get_connection")
    @patch("maintenance.services.resolve_operational_smtp_sender")
    @patch("maintenance.services.create_sqlite_backup_artifact")
    def test_backup_email_does_not_fall_back_to_settings_password(
        self, create_artifact, resolve_sender, get_connection
    ):
        resolve_sender.return_value = {
            "configured": False,
            "error": "No global SMTP fallback user is configured in Django Admin.",
            "sender_source": "global",
        }

        accepted, sent_count, error_message, result = send_sqlite_backup_email(
            actor=self.actor,
            recipient="backup@example.com",
        )

        self.assertFalse(accepted)
        self.assertEqual(sent_count, 0)
        self.assertIn("No global SMTP fallback user", error_message)
        self.assertEqual(result, {})
        self.assertEqual(mail.outbox, [])
        get_connection.assert_not_called()
        create_artifact.assert_not_called()

    @override_settings(BACKUP_MAX_ATTACHMENT_BYTES=10)
    @patch("maintenance.services.get_connection")
    @patch("maintenance.services.resolve_operational_smtp_sender")
    @patch("maintenance.services.create_sqlite_backup_artifact")
    def test_oversize_artifact_is_refused_rather_than_sent(
        self, create_artifact, resolve_sender, get_connection
    ):
        """A backup that silently stops arriving still looks healthy."""
        metadata = self._backup_artifact()
        create_artifact.return_value = metadata
        resolve_sender.return_value = {
            "configured": True,
            "from_email": "admin@greenacres.info",
            "smtp_username": "admin@greenacres.info",
            "smtp_password": "app-password",
            "sender_source": "user",
        }

        accepted, sent_count, error_message, result = send_sqlite_backup_email(
            actor=self.actor,
            recipient="backup@example.com",
        )

        self.assertFalse(accepted)
        self.assertEqual(sent_count, 0)
        self.assertIn("attachment limit", error_message)
        self.assertEqual(result, {})
        self.assertEqual(mail.outbox, [])
        get_connection.assert_not_called()

        attempt = OperationalEmailAttempt.objects.get(log_label=LOG_LABEL)
        self.assertEqual(attempt.status, OperationalEmailAttempt.Status.FAILED)
        self.assertEqual(attempt.details["error_type"], "AttachmentTooLarge")
        self.assertEqual(attempt.details["max_bytes"], 10)

    @override_settings(BACKUP_MAX_ATTACHMENT_BYTES=0)
    @patch("maintenance.services.get_connection")
    @patch("maintenance.services.resolve_operational_smtp_sender")
    @patch("maintenance.services.create_sqlite_backup_artifact")
    def test_size_guard_disabled_by_zero_limit(
        self, create_artifact, resolve_sender, get_connection
    ):
        create_artifact.return_value = self._backup_artifact()
        get_connection.side_effect = django_get_connection
        resolve_sender.return_value = {
            "configured": True,
            "from_email": "admin@greenacres.info",
            "smtp_username": "admin@greenacres.info",
            "smtp_password": "app-password",
            "sender_source": "user",
        }

        accepted, _sent_count, _error_message, _result = send_sqlite_backup_email(
            actor=self.actor,
            recipient="backup@example.com",
        )

        self.assertTrue(accepted)
        self.assertEqual(len(mail.outbox), 1)

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

User = get_user_model()

COMMAND_PATH = "maintenance.management.commands.email_db_backup"


class EmailDbBackupCommandTests(TestCase):
    """The unattended path behind the weekly database backup job."""

    def setUp(self):
        self.sender = User.objects.create_user(
            username="smtp-fallback",
            email="smtp@greenacres.info",
            password="password",
        )

    def _credential(self):
        class _Credential:
            user = self.sender

        return _Credential()

    @override_settings(BACKUP_EMAIL_RECIPIENT="")
    def test_refuses_without_a_configured_recipient(self):
        with self.assertRaisesMessage(CommandError, "No backup recipient configured"):
            call_command("email_db_backup")

    @override_settings(BACKUP_EMAIL_RECIPIENT="backup@greenacres.info")
    @patch(f"{COMMAND_PATH}.global_smtp_credential", return_value=None)
    def test_refuses_without_a_global_smtp_fallback_user(self, _credential):
        with self.assertRaisesMessage(CommandError, "No global SMTP fallback user"):
            call_command("email_db_backup")

    @override_settings(BACKUP_EMAIL_RECIPIENT="backup@greenacres.info")
    @patch(f"{COMMAND_PATH}.send_sqlite_backup_email")
    @patch(f"{COMMAND_PATH}.global_smtp_credential")
    def test_sends_to_the_configured_recipient(self, credential, send_email):
        credential.return_value = self._credential()
        send_email.return_value = (
            True,
            1,
            "",
            {"size_bytes": 2048, "timestamp": "20260920-030000"},
        )

        call_command("email_db_backup")

        send_email.assert_called_once_with(
            actor=self.sender,
            recipient="backup@greenacres.info",
        )

    @override_settings(BACKUP_EMAIL_RECIPIENT="configured@greenacres.info")
    @patch(f"{COMMAND_PATH}.send_sqlite_backup_email")
    @patch(f"{COMMAND_PATH}.global_smtp_credential")
    def test_recipient_argument_overrides_the_setting(self, credential, send_email):
        credential.return_value = self._credential()
        send_email.return_value = (True, 1, "", {"size_bytes": 1, "timestamp": "t"})

        call_command("email_db_backup", "--recipient", "override@greenacres.info")

        send_email.assert_called_once_with(
            actor=self.sender,
            recipient="override@greenacres.info",
        )

    @override_settings(BACKUP_EMAIL_RECIPIENT="backup@greenacres.info")
    @patch(f"{COMMAND_PATH}.send_sqlite_backup_email")
    @patch(f"{COMMAND_PATH}.global_smtp_credential")
    def test_failure_raises_so_systemd_records_the_run_as_failed(
        self, credential, send_email
    ):
        """A silently successful timer is indistinguishable from a working one."""
        credential.return_value = self._credential()
        send_email.return_value = (False, 0, "SMTP refused the message", {})

        with self.assertRaisesMessage(CommandError, "SMTP refused the message"):
            call_command("email_db_backup")

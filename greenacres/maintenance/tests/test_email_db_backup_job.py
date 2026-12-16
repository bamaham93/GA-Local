"""The database backup email runs as an approved Celery job."""

from unittest.mock import patch

from django.core.management.base import CommandError
from django.test import TestCase
from django_celery_beat.models import PeriodicTask
from maintenance.jobs import APPROVED_JOBS
from maintenance.tasks import email_db_backup


class EmailDbBackupJobTests(TestCase):
    def test_is_an_approved_job_that_sends_mail(self):
        job = APPROVED_JOBS["maintenance.tasks.email_db_backup"]
        self.assertTrue(job.sends_messages)

    @patch("django.core.management.call_command")
    def test_runs_the_backup_command(self, command):
        command.side_effect = lambda *a, **kw: kw["stdout"].write("Sent backup.\n")
        self.assertEqual(email_db_backup(), "Sent backup.")
        self.assertEqual(command.call_args.args, ("email_db_backup",))
        self.assertEqual(command.call_args.kwargs["recipient"], "")

    @patch(
        "django.core.management.call_command",
        side_effect=CommandError("No backup recipient configured"),
    )
    def test_a_failure_fails_the_run(self, _command):
        # A raised error marks the run failed, which sends the failure alert.
        with self.assertRaises(CommandError):
            email_db_backup()

    def test_weekly_schedule_is_seeded_and_on(self):
        task = PeriodicTask.objects.get(name="Weekly database backup email")
        self.assertEqual(task.task, "maintenance.tasks.email_db_backup")
        self.assertTrue(task.enabled)
        self.assertEqual(
            (task.crontab.minute, task.crontab.hour, task.crontab.day_of_week),
            ("0", "3", "0"),
        )

    def test_digest_schedule_is_seeded_but_off(self):
        task = PeriodicTask.objects.get(name="Weekly store digest")
        self.assertEqual(task.task, "digest.tasks.send_store_digest")
        self.assertFalse(task.enabled)
        self.assertEqual(task.kwargs, '{"period_days": 7}')

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from accounts.services import global_smtp_credential
from maintenance.services import send_sqlite_backup_email


class Command(BaseCommand):
    help = (
        "Email a compressed copy of the SQLite database. Run on schedule by "
        "the approved Celery job maintenance.tasks.email_db_backup."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--recipient",
            default="",
            help=(
                "Destination address. Defaults to settings.BACKUP_EMAIL_RECIPIENT "
                "(BACKUP_EMAIL_RECIPIENT in the environment)."
            ),
        )

    def handle(self, *args, **options):
        recipient = options["recipient"].strip() or getattr(
            settings, "BACKUP_EMAIL_RECIPIENT", ""
        )
        if not recipient:
            raise CommandError(
                "No backup recipient configured. Set BACKUP_EMAIL_RECIPIENT in "
                "the environment or pass --recipient."
            )

        # Unlike the admin-triggered send there is no logged-in user here, so
        # the global SMTP fallback account acts as the sender. Resolving it up
        # front turns a misconfiguration into a clear error instead of the
        # generic "no credential for your account" further down.
        credential = global_smtp_credential()
        if credential is None:
            raise CommandError(
                "No global SMTP fallback user is configured in Django Admin, "
                "so the unattended backup has no account to send from."
            )

        accepted, sent_count, error_message, metadata = send_sqlite_backup_email(
            actor=credential.user,
            recipient=recipient,
        )

        if not accepted:
            # Raising matters: it is what makes the scheduled job record the
            # run as failed (and send the failure alert) instead of silently
            # succeeding every week.
            raise CommandError(f"Database backup email failed: {error_message}")

        self.stdout.write(
            self.style.SUCCESS(
                f"Emailed database backup to {recipient} "
                f"({sent_count} message, {metadata['size_bytes']} bytes, "
                f"artifact {metadata['timestamp']})."
            )
        )

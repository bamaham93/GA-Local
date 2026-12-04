import time

from django.core.management.base import BaseCommand, CommandError

from integrations.services.twenty import (
    TwentySyncConfigurationError,
    deliver_due_twenty_sync_events,
)


class Command(BaseCommand):
    help = "Deliver queued CrossCut changes to Twenty."

    def add_arguments(self, parser):
        parser.add_argument(
            "--limit",
            type=int,
            default=100,
            help="Maximum queued events to process per pass.",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Report due events without posting to Twenty.",
        )
        parser.add_argument(
            "--watch",
            action="store_true",
            help="Keep polling for due events until interrupted.",
        )
        parser.add_argument(
            "--interval",
            type=float,
            default=30,
            help="Seconds between passes when --watch is used.",
        )

    def handle(self, *args, **options):
        while True:
            try:
                stats = deliver_due_twenty_sync_events(
                    limit=options["limit"],
                    dry_run=options["dry_run"],
                )
            except TwentySyncConfigurationError as exc:
                raise CommandError(str(exc)) from exc

            self.stdout.write(
                "Twenty sync: "
                f"{stats['sent']} sent, "
                f"{stats['failed']} failed, "
                f"{stats['skipped']} skipped."
            )

            if not options["watch"]:
                return
            time.sleep(options["interval"])

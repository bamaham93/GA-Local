from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from integrations.models import TwentySyncEvent
from integrations.services.twenty import queue_twenty_sync
from inventory.models import ExtraLoadItem, ShadeStructure, Shed, TruckLoad


TRACKED_MODELS = (TruckLoad, Shed, ShadeStructure, ExtraLoadItem)
MODEL_CHOICES = {
    "truckLoad": TruckLoad,
    "shed": Shed,
    "shadeStructure": ShadeStructure,
    "extraLoadItem": ExtraLoadItem,
}


class Command(BaseCommand):
    help = "Queue current CrossCut records that have never been sent to Twenty."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Report records that would be queued without creating events.",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="Queue every current record, including records with prior events.",
        )
        parser.add_argument(
            "--model",
            action="append",
            choices=MODEL_CHOICES,
            help=(
                "Limit the backfill to a model. May be supplied more than once. "
                "Defaults to all tracked models."
            ),
        )

    def handle(self, *args, **options):
        if not settings.TWENTY_SYNC_ENABLED:
            raise CommandError("TWENTY_SYNC_ENABLED must be true before backfilling.")

        queued = 0
        skipped = 0
        dry_run = options["dry_run"]
        force = options["force"]
        models = (
            tuple(MODEL_CHOICES[name] for name in dict.fromkeys(options["model"]))
            if options["model"]
            else TRACKED_MODELS
        )

        for model in models:
            source_model = model._meta.label
            previously_queued_ids = set()
            if not force:
                previously_queued_ids = set(
                    TwentySyncEvent.objects.filter(
                        source_model=source_model
                    ).values_list("source_object_id", flat=True)
                )

            for instance in model.objects.order_by("pk").iterator(chunk_size=200):
                if str(instance.pk) in previously_queued_ids:
                    skipped += 1
                    continue

                queued += 1
                if not dry_run:
                    queue_twenty_sync(instance, TwentySyncEvent.Action.CREATED)

        verb = "would queue" if dry_run else "queued"
        self.stdout.write(
            self.style.SUCCESS(
                f"Twenty backfill: {queued} {verb}, {skipped} skipped."
            )
        )


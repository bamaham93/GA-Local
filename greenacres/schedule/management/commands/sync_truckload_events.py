# schedule/management/commands/sync_truckload_events.py

from django.core.management.base import BaseCommand

from inventory.models import TruckLoad
from schedule.services import sync_events_for_truckload


class Command(BaseCommand):
    help = "Create/update CalendarEvents for TruckLoad pickup/arrival dates."

    def handle(self, *args, **options):
        count = 0
        for load in TruckLoad.objects.all():
            sync_events_for_truckload(load)
            count += 1
        self.stdout.write(self.style.SUCCESS(f"Synced events for {count} loads."))

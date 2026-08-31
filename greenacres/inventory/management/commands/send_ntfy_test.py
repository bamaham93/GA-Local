from django.core.management.base import BaseCommand, CommandError

from inventory.models import NotificationDelivery
from inventory.services.operational_notifications import send_sold_shed_ntfy_test


class Command(BaseCommand):
    help = "Send a non-mutating sold-shed-shaped ntfy test notification."

    def handle(self, *args, **options):
        delivery = send_sold_shed_ntfy_test()
        if delivery.status == NotificationDelivery.Status.SENT:
            self.stdout.write(
                self.style.SUCCESS(f"Sent ntfy test notification to {delivery.target}.")
            )
            return

        if delivery.status == NotificationDelivery.Status.SKIPPED:
            raise CommandError(
                "ntfy test notification was skipped. Verify NTFY_ENABLED=true "
                "and NTFY_EVENT_TYPES includes shed_sold."
            )

        raise CommandError(
            f"ntfy test notification failed for {delivery.target}: "
            f"{delivery.error or 'unknown error'}"
        )

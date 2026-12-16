from django.core.management.base import BaseCommand
from inventory.services.set_tag_audit_refresh import refresh
from inventory.set_tag_models import SetTagAuditSnapshot


class Command(BaseCommand):
    help = (
        "Refresh read-only furniture/Drive metadata snapshots and the website "
        "prices of confirmed matches; never update stock or links."
    )

    def handle(self, *args, **options):
        priced = refresh()
        for snapshot in SetTagAuditSnapshot.objects.order_by("source"):
            self.stdout.write(
                f"{snapshot.source}: {'complete' if snapshot.data.get('complete') else 'stale/not checked'} {snapshot.data.get('error', '')}"
            )
        if priced is None:
            self.stdout.write("Website prices were not saved; see the log.")
        else:
            self.stdout.write(f"Saved website prices on {priced} Set Tag items.")

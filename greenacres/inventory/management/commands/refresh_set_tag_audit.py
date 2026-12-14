from django.core.management.base import BaseCommand
from inventory.services.set_tag_audit_refresh import refresh
from inventory.set_tag_models import SetTagAuditSnapshot


class Command(BaseCommand):
    help = "Refresh read-only furniture/Drive metadata snapshots; never update stock or links."

    def handle(self, *args, **options):
        refresh()
        for snapshot in SetTagAuditSnapshot.objects.order_by("source"):
            self.stdout.write(
                f"{snapshot.source}: {'complete' if snapshot.data.get('complete') else 'stale/not checked'} {snapshot.data.get('error', '')}"
            )

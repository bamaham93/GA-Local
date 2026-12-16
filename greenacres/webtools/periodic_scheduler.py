"""Restrict this Beat deployment to explicitly supported report tasks."""

from django_celery_beat.schedulers import DatabaseScheduler


class ReportDatabaseScheduler(DatabaseScheduler):
    def all_as_schedule(self):
        approved = {}
        for name, entry in super().all_as_schedule().items():
            if entry.task == "webtools.tasks.email_listings_report":
                entry.options.update(queue="crosscut-reports")
                approved[name] = entry
        return approved

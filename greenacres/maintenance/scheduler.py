"""Beat scheduler that only runs approved jobs.

Schedules live in the database and are edited in the Django admin (Periodic
tasks).  Anyone with admin access could point a schedule at any registered
Celery task, including the dormant Celery copy of the database backup.  This
scheduler drops every schedule whose task is not in
``maintenance.jobs.APPROVED_JOBS`` (plus Celery's own result cleanup), and
sends the rest to the one queue the production worker consumes.
"""

import logging

from django_celery_beat.schedulers import DatabaseScheduler
from maintenance.jobs import JOB_QUEUE, is_schedulable

logger = logging.getLogger(__name__)


class ApprovedJobScheduler(DatabaseScheduler):
    def all_as_schedule(self):
        approved = {}
        for name, entry in super().all_as_schedule().items():
            if not is_schedulable(entry.task):
                logger.warning(
                    "Ignoring schedule %r: %s is not an approved job.",
                    name,
                    entry.task,
                )
                continue
            entry.options.update(queue=JOB_QUEUE)
            approved[name] = entry
        return approved

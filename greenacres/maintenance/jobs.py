"""Approved background jobs: what may be scheduled, and running one now.

Celery will happily run any registered task by name.  This module is the one
list of jobs CrossCut actually supports, so that:

- Beat only runs schedules that point at an approved job (see
  ``maintenance.scheduler``), and
- the staff "Run now" page and the Django admin action only offer those jobs.

To add a job: write a ``@shared_task`` that does the work, then add one entry
to ``APPROVED_JOBS``.  Nothing else needs to change.

The weekly database backup email is here too.  It used to run from its own
systemd timer; every scheduled job now goes through Celery, and a failed run
posts the usual ntfy job-failure alert.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import timedelta

from celery import current_app, states
from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)

#: The one queue the production worker consumes.
JOB_QUEUE = "crosscut-jobs"

#: Celery's own housekeeping task, installed by django-celery-beat.  It deletes
#: expired run-history rows, so Beat must keep running it.  It is not offered
#: on the "Run now" page.
BACKEND_CLEANUP_TASK = "celery.backend_cleanup"

#: A job that was queued or started this recently counts as still running, and
#: "Run now" refuses to start a second copy.  Stops a double-click (or two
#: people) from sending the same report twice.
DUPLICATE_WINDOW = timedelta(minutes=15)

ACTIVE_STATES = (states.PENDING, states.RECEIVED, states.STARTED, states.RETRY)


@dataclass(frozen=True)
class ApprovedJob:
    task: str
    label: str
    description: str
    #: True when running the job sends email or messages to people.  The
    #: staff page asks for confirmation before running these.
    sends_messages: bool = False


APPROVED_JOBS: dict[str, ApprovedJob] = {
    job.task: job
    for job in (
        ApprovedJob(
            task="webtools.tasks.email_listings_report",
            label="Listings report email",
            description=(
                "Compares inventory with the shed listings on the website and "
                "emails the differences to CROSSCUT_LISTINGS_REPORT_RECIPIENT."
            ),
            sends_messages=True,
        ),
        ApprovedJob(
            task="webtools.tasks.refresh_website_listings",
            label="Refresh website listings",
            description=(
                "Reads the shed listings from the website and stores them for "
                "the Website Tools pages, so those pages load without "
                "scraping the site themselves. It also saves each listed "
                "shed's retail and sale price."
            ),
        ),
        ApprovedJob(
            task="digest.tasks.send_store_digest",
            label="Send store digest",
            description=(
                "Emails each active digest recipient the sections they picked "
                "for their stores: stock against target, the load pipeline, "
                "sheds and Set Tags sold since their last digest, website price "
                "changes and website mismatches. Recipients are set up under "
                "Digest recipients in the Django admin."
            ),
            sends_messages=True,
        ),
        ApprovedJob(
            task="delivery.tasks.loading_briefs_due",
            label="Loading Briefs due",
            description=(
                "Finds ordered loads picking up soon whose driver does not have the "
                "current Loading Brief. Shows a reminder, or emails the brief if "
                "automatic sending is turned on in Loading Brief settings."
            ),
            sends_messages=True,
        ),
        ApprovedJob(
            task="maintenance.tasks.email_db_backup",
            label="Database backup email",
            description=(
                "Makes a compressed copy of the database and emails it to "
                "BACKUP_EMAIL_RECIPIENT. The run fails, and the failure alert "
                "goes out, if the email is not sent."
            ),
            sends_messages=True,
        ),
        ApprovedJob(
            task="inventory.tasks.refresh_set_tag_audit",
            label="Refresh Set Tag audit",
            description=(
                "Reads the furniture pages on the website and the approved "
                "Drive photo folders for the Set Tag audit, and saves the "
                "website retail and sale price of each confirmed Set Tag "
                "match. Never changes stock, sales or item links."
            ),
        ),
    )
}


class JobRefused(Exception):
    """Raised when a job cannot be started; the message is shown to staff."""


def is_approved(task_name: str) -> bool:
    return task_name in APPROVED_JOBS


def is_schedulable(task_name: str) -> bool:
    """Tasks Beat may run: the approved jobs plus Celery's own cleanup."""
    return is_approved(task_name) or task_name == BACKEND_CLEANUP_TASK


def runs_in_page() -> bool:
    """True when jobs run inside the web request instead of on a worker.

    That is the case on Windows Dev, where there is no Redis or worker.
    """
    return bool(getattr(settings, "CELERY_TASK_ALWAYS_EAGER", False))


def recent_runs(task_name: str, limit: int = 5):
    from django_celery_results.models import TaskResult

    return TaskResult.objects.filter(task_name=task_name).order_by("-date_created")[
        :limit
    ]


def active_run(task_name: str):
    """The run of this job still queued or running, if any."""
    from django_celery_results.models import TaskResult

    cutoff = timezone.now() - DUPLICATE_WINDOW
    return (
        TaskResult.objects.filter(
            task_name=task_name,
            status__in=ACTIVE_STATES,
            date_created__gte=cutoff,
        )
        .order_by("-date_created")
        .first()
    )


def run_job_now(task_name: str, *, user, source: str = "staff page"):
    """Start an approved job right away and return its run-history row.

    On production this queues the job for the worker, which usually starts it
    within a few seconds.  On Windows Dev it runs inside this request.

    A history row is written before the job is queued, so a second press
    while the first is still waiting is refused rather than sending twice.
    """
    from django_celery_results.models import TaskResult

    job = APPROVED_JOBS.get(task_name)
    if job is None:
        raise JobRefused(f"{task_name} is not an approved job.")

    running = active_run(task_name)
    if running is not None:
        raise JobRefused(
            f"{job.label} is already queued or running (started "
            f"{timezone.localtime(running.date_created):%b %d, %I:%M %p}). "
            "Wait for it to finish before running it again."
        )

    current_app.loader.import_default_modules()
    task = current_app.tasks.get(task_name)
    if task is None:
        raise JobRefused(f"{job.label} is not available in this deployment.")

    who = getattr(user, "get_username", lambda: "unknown")()
    trigger = f"Run now by {who} ({source})"[:255]
    task_id = str(uuid.uuid4())
    TaskResult.objects.create(
        task_id=task_id,
        task_name=task_name,
        status=states.PENDING,
        periodic_task_name=trigger,
    )
    logger.info("%s: %s (task id %s)", trigger, task_name, task_id)

    try:
        task.apply_async(
            task_id=task_id,
            queue=JOB_QUEUE,
            headers={"periodic_task_name": trigger},
        )
    except Exception as exc:
        # In page mode the job's own failure has already been recorded by the
        # result backend; only a failure to hand the job over is new here.
        row = TaskResult.objects.filter(task_id=task_id).first()
        if row is not None and row.status == states.PENDING:
            row.status = states.FAILURE
            row.result = f'"Could not start the job: {exc}"'
            row.date_done = timezone.now()
            row.save(update_fields=["status", "result", "date_done"])
        if runs_in_page():
            return row
        raise JobRefused(
            f"{job.label} could not be queued, so it did not run. Check that "
            f"Redis and the Celery worker are running. ({exc})"
        ) from exc

    # A job run inside the request (Windows Dev) does not carry the message
    # headers, so the backend stored no "started by"; put it back.
    TaskResult.objects.filter(task_id=task_id, periodic_task_name__isnull=True).update(
        periodic_task_name=trigger
    )
    return TaskResult.objects.filter(task_id=task_id).first()

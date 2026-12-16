from django.conf import settings
from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST
from django_celery_beat.models import PeriodicTask
from maintenance.forms import ManagementDatabaseBackupForm
from maintenance.jobs import (
    APPROVED_JOBS,
    JobRefused,
    active_run,
    recent_runs,
    run_job_now,
    runs_in_page,
)
from maintenance.services import send_sqlite_backup_email
from stores.decorators import management_required


@management_required
@require_POST
def email_database_backup(request):
    """Send a database backup on demand from the management dashboard.

    The configured backup address always receives a copy; the form only adds
    an optional second recipient. Restricted to the Management group by
    ``@management_required`` -- a plain login is not enough.
    """
    dashboard_url = reverse("management:dashboard")

    configured_recipient = getattr(settings, "BACKUP_EMAIL_RECIPIENT", "").strip()
    if not configured_recipient:
        messages.error(
            request,
            "No backup address is configured, so there is nowhere to send the "
            "backup. Set BACKUP_EMAIL_RECIPIENT in the server environment.",
        )
        return redirect(dashboard_url)

    form = ManagementDatabaseBackupForm(request.POST)
    if not form.is_valid():
        messages.error(
            request,
            "That does not look like a valid email address, so no backup was "
            "sent. Check the address and try again.",
        )
        return redirect(dashboard_url)

    additional = form.cleaned_data["additional_recipient"]
    recipients = [configured_recipient]
    if additional:
        recipients.append(additional)

    try:
        accepted, _sent_count, error_message, metadata = send_sqlite_backup_email(
            actor=request.user,
            recipient=recipients,
        )
    except Exception as exc:  # pragma: no cover - defensive, mirrors admin view
        accepted = False
        error_message = str(exc)
        metadata = {}

    if accepted:
        messages.success(
            request,
            "Database backup emailed to "
            f"{', '.join(recipients)} ({metadata['size_bytes']} bytes).",
        )
    else:
        messages.error(request, f"Database backup email failed: {error_message}")

    return redirect(dashboard_url)


def _superuser_only(request):
    """Return a response to send instead, or None when the user may continue."""
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path())
    if not request.user.is_superuser:
        raise PermissionDenied
    return None


def scheduled_jobs(request):
    """List the approved background jobs with their schedules and last runs.

    Superusers only: running a job can send email to people outside the
    store, so a Management login is not enough.
    """
    denied = _superuser_only(request)
    if denied is not None:
        return denied

    schedules = {}
    for periodic_task in PeriodicTask.objects.filter(
        task__in=list(APPROVED_JOBS)
    ).select_related("crontab", "interval"):
        schedules.setdefault(periodic_task.task, []).append(periodic_task)

    jobs = [
        {
            "job": job,
            "schedules": schedules.get(job.task, []),
            "runs": list(recent_runs(job.task)),
            "active": active_run(job.task),
        }
        for job in APPROVED_JOBS.values()
    ]
    return render(
        request,
        "maintenance/scheduled_jobs.html",
        {"jobs": jobs, "runs_in_page": runs_in_page()},
    )


@require_POST
def run_scheduled_job(request):
    denied = _superuser_only(request)
    if denied is not None:
        return denied

    task_name = request.POST.get("task", "")
    job = APPROVED_JOBS.get(task_name)
    if job is None:
        messages.error(request, "That is not an approved job, so nothing ran.")
        return redirect("maintenance:scheduled_jobs")

    try:
        row = run_job_now(task_name, user=request.user, source="staff page")
    except JobRefused as exc:
        messages.error(request, str(exc))
        return redirect("maintenance:scheduled_jobs")

    if runs_in_page():
        if row is not None and row.status == "SUCCESS":
            messages.success(request, f"{job.label} finished.")
        else:
            messages.error(
                request, f"{job.label} failed. The error is in its run history below."
            )
    else:
        messages.success(
            request,
            f"{job.label} is queued and usually starts within a few seconds. "
            "Refresh this page to see the result.",
        )
    return redirect("maintenance:scheduled_jobs")

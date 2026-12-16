"""
Admin for scheduled background jobs.

Schedules are django-celery-beat's Periodic tasks: Django admin → Periodic
tasks → Add.  Pick an approved job under **Task (registered)** (see
``maintenance/jobs.py``), attach a Crontab schedule with the
America/New_York timezone, and enable it.  Schedules that point at any other
task are ignored by Beat.

Run history is django-celery-results' Task results list.

The "Run selected tasks" action is replaced so that it only runs approved
jobs, only for superusers, refuses a job that is already running, and records
who pressed it.  The weekly database backup is not a Celery job; it runs from
the ``crosscut-db-backup`` systemd timer.
"""

from django.contrib import admin, messages
from django_celery_beat.admin import PeriodicTaskAdmin
from django_celery_beat.models import PeriodicTask
from maintenance.jobs import APPROVED_JOBS, JobRefused, run_job_now


class ApprovedJobPeriodicTaskAdmin(PeriodicTaskAdmin):
    def get_actions(self, request):
        actions = super().get_actions(request)
        if not request.user.is_superuser:
            actions.pop("run_tasks", None)
        return actions

    @admin.action(description="Run selected jobs now")
    def run_tasks(self, request, queryset):
        if not request.user.is_superuser:
            self.message_user(
                request, "Only superusers can run jobs.", level=messages.ERROR
            )
            return
        for periodic_task in queryset:
            if periodic_task.task not in APPROVED_JOBS:
                self.message_user(
                    request,
                    f"{periodic_task.name}: {periodic_task.task} is not an "
                    "approved job, so it was not run.",
                    level=messages.ERROR,
                )
                continue
            try:
                run_job_now(periodic_task.task, user=request.user, source="admin")
            except JobRefused as exc:
                self.message_user(request, str(exc), level=messages.ERROR)
                continue
            self.message_user(
                request,
                f"{APPROVED_JOBS[periodic_task.task].label} started. See Task "
                "results for the outcome.",
                level=messages.SUCCESS,
            )


if admin.site.is_registered(PeriodicTask):
    admin.site.unregister(PeriodicTask)
admin.site.register(PeriodicTask, ApprovedJobPeriodicTaskAdmin)

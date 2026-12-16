"""Approved background jobs: scheduler filter, Run now, admin action, alerts."""

from contextlib import contextmanager
from datetime import timedelta
from unittest.mock import Mock, patch

import pytest
from celery import current_app, shared_task, states
from django.contrib.admin.sites import AdminSite
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.contrib.messages.storage.fallback import FallbackStorage
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django_celery_beat.models import CrontabSchedule, PeriodicTask
from django_celery_results.models import TaskResult
from maintenance import alerts, jobs
from maintenance.admin import ApprovedJobPeriodicTaskAdmin
from maintenance.jobs import ApprovedJob, JobRefused, run_job_now
from maintenance.scheduler import ApprovedJobScheduler, DatabaseScheduler
from stores.helpers import MANAGEMENT_GROUP

User = get_user_model()

TEST_OK = "maintenance.tests.test_scheduled_jobs.sample_ok"
TEST_FAIL = "maintenance.tests.test_scheduled_jobs.sample_fail"


@shared_task(name=TEST_OK)
def sample_ok():
    return "all good"


@shared_task(name=TEST_FAIL)
def sample_fail():
    raise RuntimeError("website unreachable")


TEST_JOBS = {
    TEST_OK: ApprovedJob(task=TEST_OK, label="Sample job", description="ok"),
    TEST_FAIL: ApprovedJob(
        task=TEST_FAIL, label="Failing job", description="fails", sends_messages=True
    ),
}


@contextmanager
def page_mode(enabled=True):
    """Run jobs inside the request, as on Windows Dev."""
    old = current_app.conf.task_always_eager
    current_app.conf.task_always_eager = enabled
    try:
        with override_settings(CELERY_TASK_ALWAYS_EAGER=enabled):
            yield
    finally:
        current_app.conf.task_always_eager = old


@contextmanager
def approved_test_jobs():
    with patch.dict(jobs.APPROVED_JOBS, TEST_JOBS, clear=True):
        yield


# -- scheduler --------------------------------------------------------------


@pytest.mark.fast
def test_scheduler_keeps_approved_jobs_and_cleanup_and_forces_queue():
    report = Mock(task="webtools.tasks.email_listings_report", options={"queue": "x"})
    cleanup = Mock(task="celery.backend_cleanup", options={})
    backup = Mock(task="maintenance.tasks.backup_sqlite_db", options={})
    with patch.object(
        DatabaseScheduler,
        "all_as_schedule",
        return_value={"report": report, "cleanup": cleanup, "backup": backup},
    ):
        kept = ApprovedJobScheduler.all_as_schedule(
            object.__new__(ApprovedJobScheduler)
        )
    assert kept == {"report": report, "cleanup": cleanup}
    assert report.options["queue"] == jobs.JOB_QUEUE


@pytest.mark.fast
def test_backup_is_not_an_approved_job():
    assert "maintenance.tasks.backup_sqlite_db" not in jobs.APPROVED_JOBS
    assert not jobs.is_schedulable("maintenance.tasks.backup_sqlite_db")


@pytest.mark.fast
def test_every_approved_job_is_a_registered_task():
    current_app.loader.import_default_modules()
    for task_name in jobs.APPROVED_JOBS:
        assert task_name in current_app.tasks, task_name


# -- run_job_now ------------------------------------------------------------


class RunJobNowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser("boss", "boss@example.com", "pw")

    def test_refuses_unapproved_task(self):
        with self.assertRaises(JobRefused):
            run_job_now("maintenance.tasks.backup_sqlite_db", user=self.user)
        self.assertFalse(TaskResult.objects.exists())

    def test_page_mode_success_is_recorded_with_who_started_it(self):
        with approved_test_jobs(), page_mode(), patch.object(alerts, "requests") as req:
            row = run_job_now(TEST_OK, user=self.user)
        self.assertEqual(row.status, states.SUCCESS)
        self.assertIn("all good", row.result)
        self.assertEqual(row.periodic_task_name, "Run now by boss (staff page)")
        req.post.assert_not_called()

    def test_page_mode_failure_is_recorded_and_not_raised(self):
        with approved_test_jobs(), page_mode(), patch.object(alerts, "requests") as req:
            row = run_job_now(TEST_FAIL, user=self.user)
        self.assertEqual(row.status, states.FAILURE)
        self.assertIn("website unreachable", row.result)
        # No ntfy alert on Dev: the person who pressed the button sees it.
        req.post.assert_not_called()

    def test_worker_mode_queues_on_job_queue_and_records_pending(self):
        with approved_test_jobs(), page_mode(False), patch.object(
            current_app.tasks[TEST_OK], "apply_async"
        ) as apply_async:
            row = run_job_now(TEST_OK, user=self.user, source="admin")
        self.assertEqual(row.status, states.PENDING)
        kwargs = apply_async.call_args.kwargs
        self.assertEqual(kwargs["queue"], jobs.JOB_QUEUE)
        self.assertEqual(kwargs["task_id"], row.task_id)
        self.assertEqual(
            kwargs["headers"], {"periodic_task_name": "Run now by boss (admin)"}
        )

    def test_refuses_second_copy_while_first_is_waiting(self):
        with approved_test_jobs(), page_mode(False), patch.object(
            current_app.tasks[TEST_OK], "apply_async"
        ) as apply_async:
            run_job_now(TEST_OK, user=self.user)
            with self.assertRaisesMessage(JobRefused, "already queued or running"):
                run_job_now(TEST_OK, user=self.user)
        self.assertEqual(apply_async.call_count, 1)

    def test_old_stuck_run_does_not_block_forever(self):
        TaskResult.objects.create(task_id="old", task_name=TEST_OK, status="STARTED")
        TaskResult.objects.filter(task_id="old").update(
            date_created=timezone.now() - jobs.DUPLICATE_WINDOW - timedelta(minutes=1)
        )
        with approved_test_jobs(), page_mode(False), patch.object(
            current_app.tasks[TEST_OK], "apply_async"
        ):
            run_job_now(TEST_OK, user=self.user)

    def test_broker_down_is_refused_and_recorded(self):
        with approved_test_jobs(), page_mode(False), patch.object(
            current_app.tasks[TEST_OK],
            "apply_async",
            side_effect=ConnectionError("Redis refused"),
        ):
            with self.assertRaisesMessage(JobRefused, "could not be queued"):
                run_job_now(TEST_OK, user=self.user)
        row = TaskResult.objects.get(task_name=TEST_OK)
        self.assertEqual(row.status, states.FAILURE)


# -- staff page -------------------------------------------------------------


class ScheduledJobsViewTests(TestCase):
    def setUp(self):
        self.list_url = reverse("maintenance:scheduled_jobs")
        self.run_url = reverse("maintenance:run_scheduled_job")

    def test_anonymous_is_redirected_to_login(self):
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, 302)
        self.assertIn("login", response["Location"])

    def test_manager_who_is_not_superuser_is_forbidden(self):
        manager = User.objects.create_user("manager", password="pw")
        group, _ = Group.objects.get_or_create(name=MANAGEMENT_GROUP)
        manager.groups.add(group)
        self.client.force_login(manager)
        self.assertEqual(self.client.get(self.list_url).status_code, 403)
        self.assertEqual(
            self.client.post(self.run_url, {"task": TEST_OK}).status_code, 403
        )

    def test_superuser_sees_jobs_schedules_and_runs(self):
        boss = User.objects.create_superuser("boss", "boss@example.com", "pw")
        cron = CrontabSchedule.objects.create(
            minute="0", hour="7", day_of_week="0", timezone="America/New_York"
        )
        PeriodicTask.objects.create(name="Sunday sample", task=TEST_OK, crontab=cron)
        TaskResult.objects.create(task_id="r1", task_name=TEST_OK, status="SUCCESS")
        self.client.force_login(boss)
        with approved_test_jobs():
            response = self.client.get(self.list_url)
        self.assertContains(response, "Sample job")
        self.assertContains(response, "Sunday sample")
        self.assertContains(response, "SUCCESS")
        self.assertContains(response, "It sends email.")

    def test_superuser_run_now_in_page_mode(self):
        boss = User.objects.create_superuser("boss", "boss@example.com", "pw")
        self.client.force_login(boss)
        with approved_test_jobs(), page_mode():
            response = self.client.post(self.run_url, {"task": TEST_OK}, follow=True)
        self.assertContains(response, "Sample job finished.")
        self.assertEqual(TaskResult.objects.get(task_name=TEST_OK).status, "SUCCESS")

    def test_unapproved_task_is_not_run(self):
        boss = User.objects.create_superuser("boss", "boss@example.com", "pw")
        self.client.force_login(boss)
        with approved_test_jobs(), page_mode():
            response = self.client.post(
                self.run_url,
                {"task": "maintenance.tasks.backup_sqlite_db"},
                follow=True,
            )
        self.assertContains(response, "not an approved job")
        self.assertFalse(TaskResult.objects.exists())

    def test_dashboard_links_jobs_page_for_superusers_only(self):
        boss = User.objects.create_superuser("boss", "boss@example.com", "pw")
        group, _ = Group.objects.get_or_create(name=MANAGEMENT_GROUP)
        boss.groups.add(group)
        self.client.force_login(boss)
        response = self.client.get(reverse("management:dashboard"))
        self.assertContains(response, self.list_url)

        manager = User.objects.create_user("manager", password="pw")
        manager.groups.add(group)
        self.client.force_login(manager)
        response = self.client.get(reverse("management:dashboard"))
        self.assertNotContains(response, self.list_url)


# -- admin action -----------------------------------------------------------


class AdminRunNowTests(TestCase):
    def setUp(self):
        self.admin = ApprovedJobPeriodicTaskAdmin(PeriodicTask, AdminSite())
        self.factory = RequestFactory()
        cron = CrontabSchedule.objects.create(minute="0", hour="7")
        self.approved = PeriodicTask.objects.create(
            name="Sample", task=TEST_OK, crontab=cron
        )
        self.other = PeriodicTask.objects.create(
            name="Old backup", task="maintenance.tasks.backup_sqlite_db", crontab=cron
        )

    def _request(self, user):
        request = self.factory.post("/admin/")
        request.user = user
        request.session = {}
        request._messages = FallbackStorage(request)
        return request

    def test_run_action_hidden_from_non_superusers(self):
        staff = User.objects.create_user("staff", password="pw", is_staff=True)
        self.assertNotIn("run_tasks", self.admin.get_actions(self._request(staff)))

    def test_run_action_runs_only_approved_jobs(self):
        boss = User.objects.create_superuser("boss", "boss@example.com", "pw")
        request = self._request(boss)
        self.assertIn("run_tasks", self.admin.get_actions(request))
        with approved_test_jobs(), page_mode():
            self.admin.run_tasks(
                request,
                PeriodicTask.objects.filter(pk__in=[self.approved.pk, self.other.pk]),
            )
        self.assertEqual(
            list(TaskResult.objects.values_list("task_name", "periodic_task_name")),
            [(TEST_OK, "Run now by boss (admin)")],
        )
        texts = [str(m) for m in request._messages]
        self.assertTrue(any("not an approved job" in t for t in texts))


# -- failure alerts ---------------------------------------------------------


@pytest.mark.fast
@override_settings(
    NTFY_SERVER_URL="https://ntfy.example",
    NTFY_ALERT_TOPIC="ops",
    NTFY_TOKEN="tok",
    CELERY_TASK_ALWAYS_EAGER=False,
)
def test_failure_signal_sends_ntfy_alert_on_production():
    sender = Mock()
    sender.name = "webtools.tasks.email_listings_report"
    sender.request.periodic_task_name = "Sunday listings report"
    with patch.object(alerts, "requests") as req:
        alerts._on_task_failure(
            sender=sender, task_id="abc", exception=RuntimeError("SMTP down")
        )
    url = req.post.call_args.args[0]
    kwargs = req.post.call_args.kwargs
    assert url == "https://ntfy.example/ops"
    assert kwargs["headers"]["Title"] == "CrossCut job failed: Listings report email"
    assert kwargs["headers"]["Authorization"] == "Bearer tok"
    body = kwargs["data"].decode()
    assert "SMTP down" in body and "Sunday listings report" in body


@pytest.mark.fast
@override_settings(CELERY_TASK_ALWAYS_EAGER=False)
def test_alert_delivery_failure_is_swallowed():
    with patch.object(alerts, "requests") as req:
        req.post.side_effect = OSError("no network")
        assert (
            alerts.publish_job_failure_alert(
                task_name="x", task_id="1", exception=RuntimeError("boom")
            )
            is False
        )

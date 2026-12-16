"""ntfy alert when a background job fails.

Uses the operator topic that deploy and service-failure alerts already use
(``NTFY_ALERT_TOPIC``), so one subscription covers "the server is unhappy".
A crashed worker or Beat process is covered separately by systemd's
``OnFailure=crosscut-alert@...`` on their units.

Alerting must never make anything worse: every error here is logged and
swallowed.
"""

import logging
import socket
from urllib.parse import quote

import requests
from celery.signals import task_failure
from django.conf import settings
from maintenance.jobs import APPROVED_JOBS, runs_in_page

logger = logging.getLogger(__name__)


def publish_job_failure_alert(*, task_name, task_id, exception, trigger=None):
    job = APPROVED_JOBS.get(task_name)
    label = job.label if job else task_name
    lines = [
        f"Host: {socket.gethostname()}",
        f"Job: {label} ({task_name})",
        f"Started by: {trigger or 'schedule'}",
        f"Error: {str(exception)[:500] or type(exception).__name__}",
        f"Run id: {task_id}",
        "",
        "Details are under Task results in the Django admin, and on the "
        "Scheduled jobs page.",
    ]
    try:
        server = settings.NTFY_SERVER_URL.rstrip("/")
        topic = getattr(settings, "NTFY_ALERT_TOPIC", "crosscut_shed_notify_deploy")
        headers = {
            "Title": f"CrossCut job failed: {label}"[:200],
            "Priority": "high",
            "Tags": "crosscut,job,warning",
        }
        token = getattr(settings, "NTFY_TOKEN", "")
        if token:
            headers["Authorization"] = f"Bearer {token}"
        response = requests.post(
            f"{server}/{quote(topic, safe='')}",
            data="\n".join(lines).encode("utf-8"),
            headers=headers,
            timeout=getattr(settings, "NTFY_TIMEOUT_SECONDS", 5),
        )
        response.raise_for_status()
    except Exception as exc:
        logger.warning("Could not send the job failure alert for %s: %s", task_id, exc)
        return False
    return True


@task_failure.connect(dispatch_uid="maintenance.alerts.job_failure")
def _on_task_failure(sender=None, task_id=None, exception=None, **_kwargs):
    if runs_in_page():
        # Windows Dev: the person who pressed "Run now" already sees the error.
        return
    task_name = getattr(sender, "name", "unknown")
    request = getattr(sender, "request", None)
    trigger = getattr(request, "periodic_task_name", None)
    try:
        publish_job_failure_alert(
            task_name=task_name,
            task_id=task_id,
            exception=exception,
            trigger=trigger,
        )
    except Exception:  # pragma: no cover - belt and braces
        logger.exception("Job failure alert handler failed")

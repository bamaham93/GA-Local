"""The scheduled "Send store digest" job.

Approved in ``maintenance.jobs.APPROVED_JOBS``, so it can be scheduled in the
Django admin (Periodic tasks) and run from the staff "Scheduled jobs" page.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from celery import shared_task
from django.utils import timezone

logger = logging.getLogger(__name__)

DEFAULT_PERIOD_DAYS = 7


def digest_window(recipient, *, now, period_days=DEFAULT_PERIOD_DAYS):
    """``(start, end)`` for one person's digest.

    It covers everything since their last digest.  When they have never had
    one, or the last one is more than two periods old, it covers one period.
    """
    period = timedelta(days=period_days)
    last = recipient.last_sent_at
    if last is not None and now - 2 * period <= last < now:
        return last, now
    return now - period, now


def send_digest_to(recipient, *, now, period_days, sender):
    """Build and send one person's digest.

    Returns ``"sent"``, ``"empty"`` (nothing to show, so nothing was sent) or
    raises ``RuntimeError`` when the email could not be sent.
    """
    from inventory.services.operational_email import send_operational_email

    from . import render
    from .build import build_digest

    start, end = digest_window(recipient, now=now, period_days=period_days)
    digest = build_digest(recipient, start=start, end=end)
    if digest.is_empty:
        return "empty"
    ok, sent_count, error, _ = send_operational_email(
        subject=render.subject(digest),
        body=render.text(digest),
        html_body=render.html(digest),
        from_email=sender["from_email"],
        recipient=recipient.address,
        log_label="Store digest",
        smtp_username=sender["smtp_username"],
        smtp_password=sender["smtp_password"],
        attempt_details={"digest_recipient_id": recipient.pk},
    )
    if not ok or not sent_count:
        raise RuntimeError(error or "the mail server did not accept it")
    recipient.last_sent_at = end
    recipient.save(update_fields=["last_sent_at", "updated_at"])
    return "sent"


@shared_task(name="digest.tasks.send_store_digest", time_limit=600)
def send_store_digest(period_days=DEFAULT_PERIOD_DAYS):
    """Email each active recipient their store digest.

    Everyone is tried even when one send fails; the run then fails, naming
    who did not get theirs, so the failure alert goes out.
    """
    from accounts.services import resolve_operational_smtp_sender

    from .models import DigestRecipient

    period_days = int(period_days or DEFAULT_PERIOD_DAYS)
    recipients = list(
        DigestRecipient.objects.filter(active=True)
        .select_related("user")
        .prefetch_related("stores")
    )
    if not recipients:
        return "No active digest recipients."
    sender = resolve_operational_smtp_sender(None)
    if not sender["configured"]:
        raise RuntimeError(
            "The store digest needs the global SMTP fallback user set in the "
            "Django admin."
        )

    now = timezone.now()
    sent, empty, failed = [], [], []
    for recipient in recipients:
        if not recipient.address:
            failed.append(f"{recipient.name} (no email address)")
            continue
        try:
            outcome = send_digest_to(
                recipient, now=now, period_days=period_days, sender=sender
            )
        except Exception as exc:
            logger.exception("Store digest to %s failed", recipient.address)
            failed.append(f"{recipient.address} ({exc})")
            continue
        (sent if outcome == "sent" else empty).append(recipient.address)

    summary = f"Sent {len(sent)}; {len(empty)} had nothing to show."
    if failed:
        raise RuntimeError(f"{summary} Not sent to: {'; '.join(failed)}")
    return summary

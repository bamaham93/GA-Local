"""Fault-isolated delivery of shed activity notifications."""
from __future__ import annotations

import logging
from urllib.parse import quote

import requests
from django.conf import settings
from django.db import IntegrityError, transaction
from django.template.loader import render_to_string

from inventory.models import (
    NotificationDelivery,
    build_sold_email_context,
    build_sold_email_text,
)
from inventory.services.operational_email import send_operational_email

logger = logging.getLogger(__name__)

SHED_TOPIC = "crosscut_shed_notify"


def _create_delivery_once(*, event_key: str, event_type: str, channel: str, **fields):
    """Reserve one channel delivery for an event, even under concurrent saves."""
    try:
        with transaction.atomic():
            delivery, created = NotificationDelivery.objects.get_or_create(
                event_key=event_key,
                channel=channel,
                defaults={"event_type": event_type, **fields},
            )
        return delivery, created
    except IntegrityError:
        return NotificationDelivery.objects.get(
            event_key=event_key, channel=channel
        ), False


def _publish_ntfy(
    *, event_key: str, event_type: str, title: str, message: str, priority: str
) -> None:
    topic = getattr(settings, "NTFY_TOPIC", SHED_TOPIC)
    delivery, created = _create_delivery_once(
        event_key=event_key,
        event_type=event_type,
        channel=NotificationDelivery.Channel.NTFY,
        status=NotificationDelivery.Status.SKIPPED,
        target=topic,
        priority=priority,
    )
    if not created:
        return

    if not getattr(settings, "NTFY_ENABLED", False):
        return

    try:
        server = settings.NTFY_SERVER_URL.rstrip("/")
        url = f"{server}/{quote(topic, safe='')}"
        headers = {"Title": title, "Priority": priority}
        token = getattr(settings, "NTFY_TOKEN", "")
        if token:
            headers["Authorization"] = f"Bearer {token}"
        response = requests.post(
            url,
            data=message.encode("utf-8"),
            headers=headers,
            timeout=settings.NTFY_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
    except Exception as exc:  # ntfy must never interrupt business operations
        logger.warning("ntfy delivery failed for %s: %s", event_key, exc)
        delivery.status = NotificationDelivery.Status.FAILED
        delivery.error = str(exc)[:500]
        delivery.save(update_fields=["status", "error", "updated_at"])
        return

    delivery.status = NotificationDelivery.Status.SENT
    delivery.error = ""
    delivery.save(update_fields=["status", "error", "updated_at"])


def notify_shed_sold(shed, status_log_id: int) -> str:
    event_key = f"shed_sold:{shed.pk}:{status_log_id}"
    _publish_ntfy(
        event_key=event_key,
        event_type=NotificationDelivery.EventType.SHED_SOLD,
        title="Shed sold",
        message=f"Shed {shed.serial} was sold.",
        priority="low",
    )
    return event_key


def notify_load_received(load) -> str:
    event_key = f"load_received:{load.pk}:{load.received_date.isoformat()}"
    _publish_ntfy(
        event_key=event_key,
        event_type=NotificationDelivery.EventType.LOAD_RECEIVED,
        title="Load received",
        message=f"{load} was received.",
        priority="default",
    )
    return event_key


def track_sold_email(event_key: str | None) -> None:
    """Track the existing Gmail compose hand-off separately from ntfy."""
    if not event_key:
        return
    _create_delivery_once(
        event_key=event_key,
        event_type=NotificationDelivery.EventType.SHED_SOLD,
        channel=NotificationDelivery.Channel.EMAIL,
        status=NotificationDelivery.Status.PREPARED,
        target=settings.SHED_NOTIFICATION_EMAIL,
    )


def sold_shed_native_email_enabled() -> bool:
    return bool(getattr(settings, "SOLD_SHED_SMTP_ENABLED", False))


def sold_shed_native_email_validation_mode() -> bool:
    return bool(getattr(settings, "SOLD_SHED_SMTP_VALIDATION_MODE", True))


def should_open_sold_gmail_compose() -> bool:
    """Keep Gmail compose until SMTP is the final notification path."""
    return (
        not sold_shed_native_email_enabled()
        or sold_shed_native_email_validation_mode()
    )


def _sold_shed_email_subject(shed) -> str:
    return f"{shed.serial} {shed.get_style_display()} {shed.width}x{shed.length}"


def _sold_shed_native_email_target() -> str:
    if sold_shed_native_email_validation_mode():
        return getattr(
            settings,
            "SOLD_SHED_SMTP_TEST_RECIPIENT",
            "jacob@greenacresoutdoor.com",
        )
    return settings.SHED_NOTIFICATION_EMAIL


def send_sold_shed_native_email(event_key: str | None, shed) -> dict[str, object]:
    """Send and track the native SMTP sold-shed email without blocking the sale."""
    if not event_key:
        return {"attempted": False, "accepted": False, "message": ""}

    delivery, _created = _create_delivery_once(
        event_key=event_key,
        event_type=NotificationDelivery.EventType.SHED_SOLD,
        channel=NotificationDelivery.Channel.EMAIL,
        status=NotificationDelivery.Status.PREPARED,
        target=settings.SHED_NOTIFICATION_EMAIL,
    )

    if not sold_shed_native_email_enabled():
        delivery.status = NotificationDelivery.Status.PREPARED
        delivery.error = ""
        delivery.save(update_fields=["status", "error", "updated_at"])
        return {"attempted": False, "accepted": False, "message": ""}

    target = _sold_shed_native_email_target()
    delivery.target = target

    context = build_sold_email_context(shed)
    subject = _sold_shed_email_subject(shed)
    body = build_sold_email_text(context)
    html_body = render_to_string("emails/sold_shed.html", context)
    from_email = getattr(settings, "SOLD_SHED_SMTP_FROM_EMAIL", "") or getattr(
        settings, "DEFAULT_FROM_EMAIL", ""
    )
    accepted, sent_count, error_message, _details = send_operational_email(
        subject=subject,
        body=body,
        html_body=html_body,
        from_email=from_email,
        recipient=target,
        log_label="CrossCut sold-shed SMTP email",
    )
    if accepted:
        delivery.status = NotificationDelivery.Status.SENT
        delivery.error = ""
        delivery.save(update_fields=["target", "status", "error", "updated_at"])
        return {
            "attempted": True,
            "accepted": True,
            "sent_count": sent_count,
            "target": target,
            "message": (
                f"SMTP server accepted {sent_count} sold-shed email(s) "
                f"to {target}."
            ),
        }

    delivery.status = NotificationDelivery.Status.FAILED
    delivery.error = error_message[:500]
    delivery.save(update_fields=["target", "status", "error", "updated_at"])
    return {
        "attempted": True,
        "accepted": False,
        "target": target,
        "message": error_message,
    }

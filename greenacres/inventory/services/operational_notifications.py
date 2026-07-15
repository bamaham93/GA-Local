"""Fault-isolated delivery of shed activity notifications."""
from __future__ import annotations

import logging
from urllib.parse import quote

import requests
from django.conf import settings
from django.db import IntegrityError, transaction

from inventory.models import NotificationDelivery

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

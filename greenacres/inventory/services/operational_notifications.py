"""Fault-isolated delivery of shed activity notifications."""

from __future__ import annotations

import logging
from urllib.parse import quote

import requests
from accounts.services import resolve_operational_smtp_sender
from django.conf import settings
from django.db import IntegrityError, transaction
from django.template.loader import render_to_string
from django.utils import timezone
from inventory.models import (
    NotificationDelivery,
    Shed,
    build_sold_email_context,
    build_sold_email_text,
)
from inventory.notification_events import SHED_SOLD
from inventory.services.operational_email import (
    record_operational_email_attempt,
    send_operational_email,
)
from notifications.compose import send_for_event
from notifications.dispatch import (
    dedupe_addresses,
    dispatch_event,
    prepare_deliveries,
)
from notifications.events import Event

logger = logging.getLogger(__name__)

SHED_TOPIC = "crosscut_shed_notify"
SOLD_SHED_EMAIL_LOG_LABEL = "CrossCut sold-shed SMTP email"
SOLD_SHED_WORKFLOW_TEST_RECIPIENT = "jacob@greenacres.info"
NTFY_EVENT_FEATURE_FLAGS = {
    NotificationDelivery.EventType.SET_TAG_SOLD.value: "ntfy_set_tag_sold_notifications",
    NotificationDelivery.EventType.SHED_SOLD.value: "ntfy_shed_sold_notifications",
    NotificationDelivery.EventType.LOAD_RECEIVED.value: (
        "ntfy_load_received_notifications"
    ),
}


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
        return (
            NotificationDelivery.objects.get(event_key=event_key, channel=channel),
            False,
        )


def _ntfy_event_feature_flag(event_type: str) -> str:
    return NTFY_EVENT_FEATURE_FLAGS.get(str(event_type).strip().lower(), "")


def _ntfy_event_type_enabled(event_type: str) -> bool:
    feature_flag = _ntfy_event_feature_flag(event_type)
    if not feature_flag:
        return False
    return bool(getattr(settings, "FEATURE_FLAGS", {}).get(feature_flag, False))


def _publish_ntfy(
    *,
    event_key: str,
    event_type: str,
    title: str,
    message: str,
    priority: str,
    is_test: bool = False,
) -> None:
    if is_test:
        topic = getattr(settings, "NTFY_TEST_TOPIC", f"{SHED_TOPIC}_test")
    elif event_type == NotificationDelivery.EventType.SET_TAG_SOLD:
        topic = getattr(settings, "NTFY_SET_TAG_TOPIC", "crosscut_set_tags")
    else:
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

    if not _ntfy_event_type_enabled(event_type):
        feature_flag = _ntfy_event_feature_flag(event_type)
        delivery.error = (
            f"Feature flag {feature_flag} is disabled."
            if feature_flag
            else f"No ntfy feature flag is configured for {event_type}."
        )
        delivery.save(update_fields=["error", "updated_at"])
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


def _sold_shed_ntfy_payload(
    shed,
    *,
    extra_context: dict[str, object] | None = None,
    title_prefix: str = "",
) -> dict[str, str]:
    context = build_sold_email_context(shed)
    if extra_context:
        context.update(extra_context)
    return {
        "title": f"{title_prefix}{_sold_shed_email_subject(shed)}",
        "message": build_sold_email_text(context),
        "priority": "low",
    }


def sold_shed_event_key(shed, status_log_id: int) -> str:
    return f"shed_sold:{shed.pk}:{status_log_id}"


def notify_shed_sold(shed, status_log_id: int) -> str:
    event_key = sold_shed_event_key(shed, status_log_id)
    _publish_ntfy(
        event_key=event_key,
        event_type=NotificationDelivery.EventType.SHED_SOLD,
        **_sold_shed_ntfy_payload(shed),
    )
    return event_key


def _notify_sold_shed_email_mirror(
    event_key: str,
    shed,
    *,
    is_test_notification: bool = False,
) -> None:
    extra_context = None
    title_prefix = ""
    if is_test_notification:
        extra_context = {"is_test_notification": True}
        title_prefix = "TEST - "
    _publish_ntfy(
        event_key=event_key,
        event_type=NotificationDelivery.EventType.SHED_SOLD,
        is_test=is_test_notification,
        **_sold_shed_ntfy_payload(
            shed,
            extra_context=extra_context,
            title_prefix=title_prefix,
        ),
    )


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


def _sold_shed_event(event_key: str, shed, *, user=None, **audit) -> Event:
    return Event(
        type=SHED_SOLD,
        key=event_key,
        actor=user,
        data={"shed": shed},
        audit={"shed_id": shed.pk, "shed_serial": shed.serial, **audit},
    )


def track_sold_email(event_key: str | None) -> None:
    """Record the planned sold-shed emails before any SMTP attempt is made."""
    if event_key:
        prepare_deliveries(Event(type=SHED_SOLD, key=event_key))


def _sold_shed_email_subject(shed) -> str:
    return f"{shed.serial} {shed.get_style_display()} {shed.width}x{shed.length}"


def _format_targets(targets: list[str]) -> str:
    return ", ".join(targets)


def _sold_shed_attempt_serial(attempt) -> str:
    details = attempt.details or {}
    serial = str(details.get("shed_serial") or "").strip()
    if serial:
        return serial
    subject = str(attempt.subject or "").strip()
    if subject.startswith("TEST EMAIL - "):
        subject = subject.removeprefix("TEST EMAIL - ").strip()
    if not subject:
        return ""
    return subject.split(maxsplit=1)[0]


def shed_for_sold_email_attempt(attempt) -> Shed | None:
    if attempt.log_label != SOLD_SHED_EMAIL_LOG_LABEL:
        return None
    details = attempt.details or {}
    shed_id = details.get("shed_id")
    if shed_id:
        shed = Shed.objects.filter(pk=shed_id).first()
        if shed:
            return shed
    serial = _sold_shed_attempt_serial(attempt)
    if not serial:
        return None
    return Shed.objects.filter(serial__iexact=serial).first()


def _send_sold_shed_email_messages(
    *,
    shed,
    user,
    targets: list[str],
    log_label: str,
    extra_context: dict[str, object] | None = None,
    subject_prefix: str = "",
    attempt_details: dict[str, object] | None = None,
) -> dict[str, object]:
    target_label = _format_targets(targets)
    context = build_sold_email_context(shed)
    if extra_context:
        context.update(extra_context)
    subject = f"{subject_prefix}{_sold_shed_email_subject(shed)}"
    body = build_sold_email_text(context)
    html_body = render_to_string("emails/sold_shed.html", context)
    smtp_sender = resolve_operational_smtp_sender(user)
    if not smtp_sender["configured"]:
        record_operational_email_attempt(
            log_label=log_label,
            status="failed",
            subject=subject,
            from_email="",
            recipient=target_label,
            smtp_username="",
            error_message=str(smtp_sender["error"]),
            details={
                **(attempt_details or {}),
                "error_type": "CredentialConfigurationError",
                "sender_source": smtp_sender["sender_source"],
                "recipients": targets,
            },
        )
        return {
            "attempted": True,
            "accepted": False,
            "target": target_label,
            "targets": targets,
            "sender_source": smtp_sender["sender_source"],
            "message": smtp_sender["error"],
        }

    accepted, sent_count, error_message, _details = send_operational_email(
        subject=subject,
        body=body,
        html_body=html_body,
        from_email=smtp_sender["from_email"],
        recipient=targets,
        log_label=log_label,
        smtp_username=smtp_sender["smtp_username"],
        smtp_password=smtp_sender["smtp_password"],
        attempt_details=attempt_details,
    )
    if accepted:
        return {
            "attempted": True,
            "accepted": True,
            "sent_count": sent_count,
            "target": target_label,
            "targets": targets,
            "sender_source": smtp_sender["sender_source"],
            "message": (f"SMTP server accepted the sold-shed email to {target_label}."),
        }

    return {
        "attempted": True,
        "accepted": False,
        "target": target_label,
        "targets": targets,
        "sender_source": smtp_sender["sender_source"],
        "message": error_message,
    }


def _sold_email_outcome(results) -> dict[str, object]:
    """Summarize every rule's delivery for the one message staff see."""
    if not results:
        return {
            "attempted": False,
            "accepted": False,
            "target": "",
            "targets": [],
            "message": "No sold-shed email rule is turned on in Django Admin.",
        }
    problems = [result for result in results if not result.accepted]
    targets = dedupe_addresses(
        address for result in results for address in result.targets
    )
    return {
        "attempted": True,
        "accepted": not problems,
        "sent_count": sum(result.sent_count for result in results),
        "target": _format_targets(targets),
        "targets": targets,
        "sender_source": next(
            (result.sender_source for result in results if result.sender_source), ""
        ),
        "message": (
            " ".join(result.message for result in problems)
            if problems
            else f"SMTP server accepted the sold-shed email to {_format_targets(targets)}."
        ),
    }


def send_sold_shed_native_email(
    event_key: str | None, shed, *, user=None
) -> dict[str, object]:
    """Send the sold-shed email once per sale, without blocking the sale."""
    if not event_key:
        return {"attempted": False, "accepted": False, "message": ""}

    _notify_sold_shed_email_mirror(event_key, shed)
    event = _sold_shed_event(event_key, shed, user=user)
    return _sold_email_outcome(
        dispatch_event(event) + send_for_event(event, prefix="shed-sold")
    )


def sold_shed_workflow_test_targets(extra_targets: list[str]) -> list[str]:
    return dedupe_addresses([SOLD_SHED_WORKFLOW_TEST_RECIPIENT, *extra_targets])


def _build_sold_shed_workflow_test_shed() -> Shed:
    return Shed(
        serial="TEST-SOLD",
        width=Shed.Width.W10,
        length=Shed.Length.L16,
        style=Shed.Style.MONTEREY,
        siding_painted=True,
        siding_color=Shed.Color.CLAY,
        trim_color=Shed.Color.WHITE,
        roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
        status=Shed.Status.SOLD,
        customer_code="TEST",
    )


def send_sold_shed_ntfy_test() -> NotificationDelivery:
    test_shed = _build_sold_shed_workflow_test_shed()
    event_key = f"shed_sold_ntfy_test:{timezone.now().strftime('%Y%m%d%H%M%S%f')}"
    _publish_ntfy(
        event_key=event_key,
        event_type=NotificationDelivery.EventType.SHED_SOLD,
        is_test=True,
        **_sold_shed_ntfy_payload(
            test_shed,
            extra_context={"is_test_notification": True},
            title_prefix="TEST - ",
        ),
    )
    return NotificationDelivery.objects.get(
        event_key=event_key,
        channel=NotificationDelivery.Channel.NTFY,
    )


def send_sold_shed_workflow_test_email(
    *, user, extra_targets: list[str]
) -> dict[str, object]:
    targets = sold_shed_workflow_test_targets(extra_targets)
    test_shed = _build_sold_shed_workflow_test_shed()
    event_key = (
        "shed_sold_email_workflow_test:" f"{timezone.now().strftime('%Y%m%d%H%M%S%f')}"
    )
    _notify_sold_shed_email_mirror(
        event_key,
        test_shed,
        is_test_notification=True,
    )
    return _send_sold_shed_email_messages(
        shed=test_shed,
        user=user,
        targets=targets,
        log_label="CrossCut sold-shed SMTP workflow test email",
        extra_context={"is_test_email": True},
        subject_prefix="TEST EMAIL - ",
        attempt_details={
            "event_key": event_key,
            "is_test_email": True,
            "shed_serial": test_shed.serial,
            "recipients": targets,
        },
    )


def resend_sold_shed_email_from_attempt(attempt, *, user) -> dict[str, object]:
    shed = shed_for_sold_email_attempt(attempt)
    if not shed:
        return {
            "attempted": False,
            "accepted": False,
            "message": "Could not find a CrossCut shed for this sold-shed email attempt.",
        }

    # A new key makes this a deliberate resend, separate from duplicate handling.
    event_key = (
        f"shed_sold_resend:{shed.pk}:{attempt.pk}:"
        f"{timezone.now().strftime('%Y%m%d%H%M%S%f')}"
    )
    results = dispatch_event(
        _sold_shed_event(
            event_key,
            shed,
            user=user,
            resend=True,
            resend_of_attempt_id=attempt.pk,
        ),
        only_rule=(attempt.details or {}).get("rule"),
    )
    if any(result.targets for result in results):
        _notify_sold_shed_email_mirror(event_key, shed)
    return _sold_email_outcome(results)

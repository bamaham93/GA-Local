"""Fault-isolated delivery of shed activity notifications."""
from __future__ import annotations

import logging
from urllib.parse import quote

import requests
from django.conf import settings
from django.db import IntegrityError, transaction
from django.template.loader import render_to_string
from django.utils import timezone

from accounts.services import resolve_operational_smtp_sender
from inventory.models import (
    NotificationDelivery,
    Shed,
    SoldShedEmailRecipient,
    build_sold_email_context,
    build_sold_email_text,
)
from inventory.services.operational_email import (
    record_operational_email_attempt,
    send_operational_email,
)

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
        return NotificationDelivery.objects.get(
            event_key=event_key, channel=channel
        ), False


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


def track_sold_email(event_key: str | None) -> None:
    """Track the sold-shed email channel before the SMTP attempt is made."""
    if not event_key:
        return
    _create_delivery_once(
        event_key=event_key,
        event_type=NotificationDelivery.EventType.SHED_SOLD,
        channel=NotificationDelivery.Channel.EMAIL,
        status=NotificationDelivery.Status.PREPARED,
        target=_format_targets(_sold_shed_native_email_targets()),
    )


def _sold_shed_email_subject(shed) -> str:
    return f"{shed.serial} {shed.get_style_display()} {shed.width}x{shed.length}"


def _sold_shed_native_email_targets() -> list[str]:
    return list(
        SoldShedEmailRecipient.objects.order_by("email").values_list(
            "email", flat=True
        )
    )


def _format_targets(targets: list[str]) -> str:
    return ", ".join(targets)


def _dedupe_targets(targets: list[str]) -> list[str]:
    deduped = []
    seen = set()
    for target in targets:
        key = target.strip().lower()
        if key and key not in seen:
            seen.add(key)
            deduped.append(target.strip())
    return deduped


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
            "message": (
                f"SMTP server accepted the sold-shed email to {target_label}."
            ),
        }

    return {
        "attempted": True,
        "accepted": False,
        "target": target_label,
        "targets": targets,
        "sender_source": smtp_sender["sender_source"],
        "message": error_message,
    }


def send_sold_shed_native_email(
    event_key: str | None, shed, *, user=None
) -> dict[str, object]:
    """Send and track the native SMTP sold-shed email without blocking the sale."""
    if not event_key:
        return {"attempted": False, "accepted": False, "message": ""}

    _notify_sold_shed_email_mirror(event_key, shed)

    delivery, _created = _create_delivery_once(
        event_key=event_key,
        event_type=NotificationDelivery.EventType.SHED_SOLD,
        channel=NotificationDelivery.Channel.EMAIL,
        status=NotificationDelivery.Status.PREPARED,
        target=_format_targets(_sold_shed_native_email_targets()),
    )

    targets = _sold_shed_native_email_targets()
    target_label = _format_targets(targets)
    delivery.target = target_label
    if not targets:
        message = "No sold-shed email recipients are configured in Django Admin."
        delivery.status = NotificationDelivery.Status.FAILED
        delivery.error = message
        delivery.save(update_fields=["target", "status", "error", "updated_at"])
        return {
            "attempted": True,
            "accepted": False,
            "target": target_label,
            "targets": targets,
            "message": message,
        }

    result = _send_sold_shed_email_messages(
        shed=shed,
        user=user,
        targets=targets,
        log_label=SOLD_SHED_EMAIL_LOG_LABEL,
        attempt_details={
            "event_key": event_key,
            "shed_id": shed.pk,
            "shed_serial": shed.serial,
            "recipients": targets,
        },
    )
    if not result["accepted"]:
        delivery.status = NotificationDelivery.Status.FAILED
        delivery.error = str(result["message"])[:500]
        delivery.save(update_fields=["target", "status", "error", "updated_at"])
        return result

    delivery.status = NotificationDelivery.Status.SENT
    delivery.error = ""
    delivery.save(update_fields=["target", "status", "error", "updated_at"])
    return result


def sold_shed_workflow_test_targets(extra_targets: list[str]) -> list[str]:
    return _dedupe_targets([SOLD_SHED_WORKFLOW_TEST_RECIPIENT, *extra_targets])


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
        "shed_sold_email_workflow_test:"
        f"{timezone.now().strftime('%Y%m%d%H%M%S%f')}"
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

    targets = _sold_shed_native_email_targets()
    target_label = _format_targets(targets)
    event_key = (
        f"shed_sold_resend:{shed.pk}:{attempt.pk}:"
        f"{timezone.now().strftime('%Y%m%d%H%M%S%f')}"
    )
    delivery, _created = _create_delivery_once(
        event_key=event_key,
        event_type=NotificationDelivery.EventType.SHED_SOLD,
        channel=NotificationDelivery.Channel.EMAIL,
        status=NotificationDelivery.Status.PREPARED,
        target=target_label,
    )
    if not targets:
        message = "No sold-shed email recipients are configured in Django Admin."
        delivery.status = NotificationDelivery.Status.FAILED
        delivery.error = message
        delivery.save(update_fields=["status", "error", "updated_at"])
        return {
            "attempted": True,
            "accepted": False,
            "target": target_label,
            "targets": targets,
            "message": message,
        }

    _notify_sold_shed_email_mirror(event_key, shed)

    result = _send_sold_shed_email_messages(
        shed=shed,
        user=user,
        targets=targets,
        log_label=SOLD_SHED_EMAIL_LOG_LABEL,
        attempt_details={
            "event_key": event_key,
            "shed_id": shed.pk,
            "shed_serial": shed.serial,
            "recipients": targets,
            "resend": True,
            "resend_of_attempt_id": attempt.pk,
        },
    )
    if result["accepted"]:
        delivery.status = NotificationDelivery.Status.SENT
        delivery.error = ""
    else:
        delivery.status = NotificationDelivery.Status.FAILED
        delivery.error = str(result["message"])[:500]
    delivery.save(update_fields=["status", "error", "updated_at"])
    return result

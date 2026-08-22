"""Fault-isolated delivery of shed activity notifications."""
from __future__ import annotations

import logging
from urllib.parse import quote

import requests
from django.conf import settings
from django.db import IntegrityError, transaction
from django.template.loader import render_to_string

from accounts.services import resolve_user_smtp_sender
from accounts.models import UserEmailCredential, UserEmailCredentialSettings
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
SOLD_SHED_WORKFLOW_TEST_RECIPIENT = "jacob@greenacres.info"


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


def _user_smtp_credential(user) -> UserEmailCredential | None:
    if not user or not getattr(user, "is_authenticated", False):
        return None
    return UserEmailCredential.objects.filter(user=user).select_related("user").first()


def _credential_password(credential: UserEmailCredential) -> tuple[bool, str, str]:
    try:
        return True, credential.get_app_password(), ""
    except (ImproperlyConfigured, ValidationError) as exc:
        return False, "", str(exc)


def _credential_sender(
    credential: UserEmailCredential | None, *, source: str, missing_message: str
) -> dict[str, object]:
    if not credential:
        return {
            "configured": False,
            "error": missing_message,
            "sender_source": source,
        }
    if not credential.is_enabled:
        return {
            "configured": False,
            "error": f"SMTP credential for {credential.user.get_username()} is disabled.",
            "sender_source": source,
        }
    if not credential.has_app_password:
        return {
            "configured": False,
            "error": (
                f"No Google App Password is stored for "
                f"{credential.user.get_username()}."
            ),
            "sender_source": source,
        }
    ok, password, error_message = _credential_password(credential)
    if not ok:
        return {
            "configured": False,
            "error": error_message,
            "sender_source": source,
        }
    return {
        "configured": True,
        "from_email": credential.sender_email,
        "smtp_username": credential.sender_email,
        "smtp_password": password,
        "sender_source": source,
        "credential_user": credential.user.get_username(),
    }


def _global_smtp_credential() -> UserEmailCredential | None:
    settings_obj = (
        UserEmailCredentialSettings.objects.select_related("global_smtp_user")
        .filter(singleton_key="default")
        .first()
    )
    if not settings_obj:
        return None
    if not settings_obj.global_smtp_user_id:
        return None
    return _user_smtp_credential(settings_obj.global_smtp_user)


def _sold_shed_smtp_sender(user) -> dict[str, object]:
    actor_sender = _credential_sender(
        _user_smtp_credential(user),
        source="user",
        missing_message=(
            "No SMTP credential is saved for your account. Configure one on "
            "your account or ask an admin to set a global SMTP fallback user."
        ),
    )
    if actor_sender["configured"]:
        return actor_sender

    global_sender = _credential_sender(
        _global_smtp_credential(),
        source="global",
        missing_message=(
            "No global SMTP fallback user is configured in Django Admin."
        ),
    )
    if global_sender["configured"]:
        return global_sender

    return {
        "configured": False,
        "error": f"{actor_sender['error']} {global_sender['error']}",
        "sender_source": "global",
    }


def _send_sold_shed_email_messages(
    *,
    shed,
    user,
    targets: list[str],
    log_label: str,
    extra_context: dict[str, object] | None = None,
) -> dict[str, object]:
    target_label = _format_targets(targets)
    context = build_sold_email_context(shed)
    if extra_context:
        context.update(extra_context)
    subject = _sold_shed_email_subject(shed)
    body = build_sold_email_text(context)
    html_body = render_to_string("emails/sold_shed.html", context)
    smtp_sender = resolve_user_smtp_sender(user)
    if not smtp_sender["configured"]:
        for recipient in targets:
            record_operational_email_attempt(
                log_label=log_label,
                status="failed",
                subject=subject,
                from_email="",
                recipient=recipient,
                smtp_username="",
                error_message=str(smtp_sender["error"]),
                details={
                    "error_type": "CredentialConfigurationError",
                    "sender_source": smtp_sender["sender_source"],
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

    total_sent = 0
    failures = []
    for recipient in targets:
        accepted, sent_count, error_message, _details = send_operational_email(
            subject=subject,
            body=body,
            html_body=html_body,
            from_email=smtp_sender["from_email"],
            recipient=recipient,
            log_label=log_label,
            smtp_username=smtp_sender["smtp_username"],
            smtp_password=smtp_sender["smtp_password"],
        )
        if accepted:
            total_sent += sent_count
        else:
            failures.append(f"{recipient}: {error_message}")

    if not failures:
        return {
            "attempted": True,
            "accepted": True,
            "sent_count": total_sent,
            "target": target_label,
            "targets": targets,
            "sender_source": smtp_sender["sender_source"],
            "message": (
                f"SMTP server accepted {total_sent} sold-shed email(s) "
                f"to {target_label}."
            ),
        }

    return {
        "attempted": True,
        "accepted": False,
        "target": target_label,
        "targets": targets,
        "sender_source": smtp_sender["sender_source"],
        "message": "; ".join(failures),
    }


def send_sold_shed_native_email(
    event_key: str | None, shed, *, user=None
) -> dict[str, object]:
    """Send and track the native SMTP sold-shed email without blocking the sale."""
    if not event_key:
        return {"attempted": False, "accepted": False, "message": ""}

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
        log_label="CrossCut sold-shed SMTP email",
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


def send_sold_shed_workflow_test_email(
    *, user, extra_targets: list[str]
) -> dict[str, object]:
    test_shed = Shed(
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
    return _send_sold_shed_email_messages(
        shed=test_shed,
        user=user,
        targets=sold_shed_workflow_test_targets(extra_targets),
        log_label="CrossCut sold-shed SMTP workflow test email",
        extra_context={"is_test_email": True},
    )

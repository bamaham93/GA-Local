"""Deliver an event through its enabled rules, once per occurrence and rule.

The delivery row is a claim, not only a record. ``PREPARED`` becomes ``SENDING``
in a single conditional UPDATE, so a double click, a refresh or two workers can
make at most one SMTP call. A row that already exists never grants permission to
send again. A deliberate resend uses a new occurrence key.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass, field

from django.db import IntegrityError, transaction
from django.utils import timezone

from .events import Event, RenderedMessage, get_event

logger = logging.getLogger(__name__)

UNCERTAIN_NOTE = (
    "The mail server may still have accepted it. Check with a recipient before "
    "sending again."
)


@dataclass(frozen=True)
class DispatchResult:
    rule_key: str
    status: str
    targets: list[str] = field(default_factory=list)
    message: str = ""
    sent_count: int = 0
    sender_source: str = ""
    duplicate: bool = False
    delivery_id: int | None = None

    @property
    def accepted(self) -> bool:
        return self.status == "sent" and not self.duplicate


def dedupe_addresses(addresses: Iterable[str]) -> list[str]:
    """Trim and drop case-insensitive repeats, keeping the first spelling."""
    seen: set[str] = set()
    result = []
    for address in addresses:
        address = (address or "").strip()
        if address and address.lower() not in seen:
            seen.add(address.lower())
            result.append(address)
    return result


def enabled_rules(event_type: str):
    from .models import NotificationRule

    return NotificationRule.objects.filter(
        event_type=event_type, enabled=True
    ).select_related("recipient_list", "optional_recipient_list")


def prepare_deliveries(event: Event) -> None:
    """Record what is about to be sent, before any SMTP work starts."""
    for rule in enabled_rules(event.type):
        _reserve(event, rule, rule.recipients())


def dispatch_event(
    event: Event, *, only_rule: str | None = None
) -> list[DispatchResult]:
    rules = enabled_rules(event.type)
    if only_rule:
        rules = rules.filter(slug=only_rule)
    results = []
    for rule in rules:
        try:
            results.append(deliver(event, rule))
        except (
            Exception
        ) as exc:  # one rule must not stop another, or the business action
            logger.exception("Notification rule %s failed for %s", rule.slug, event.key)
            results.append(DispatchResult(rule.slug, "failed", message=str(exc)[:500]))
    return results


def _reserve(event: Event, rule, targets: list[str]):
    from inventory.models import NotificationDelivery

    actor = event.actor if getattr(event.actor, "pk", None) else None
    lookup = {
        "event_key": event.key,
        "channel": NotificationDelivery.Channel.EMAIL,
        "rule_key": rule.slug,
    }
    try:
        with transaction.atomic():
            delivery, _created = NotificationDelivery.objects.get_or_create(
                **lookup,
                defaults={
                    "event_type": event.type,
                    "status": NotificationDelivery.Status.PREPARED,
                    "target": ", ".join(targets)[:255],
                    "recipients": targets,
                    "actor": actor,
                },
            )
    except IntegrityError:
        delivery = NotificationDelivery.objects.get(**lookup)
    return delivery


def deliver(
    event: Event,
    rule,
    *,
    extra_recipients: Iterable[str] = (),
    message: RenderedMessage | None = None,
) -> DispatchResult:
    """Send one rule's message for one occurrence, at most once."""
    from accounts.services import resolve_operational_smtp_sender
    from inventory.models import NotificationDelivery
    from inventory.services.operational_email import (
        record_operational_email_attempt,
        send_operational_email,
    )

    Status = NotificationDelivery.Status
    definition = get_event(event.type)
    targets = dedupe_addresses([*rule.recipients(), *extra_recipients])
    delivery = _reserve(event, rule, targets)
    claimed = NotificationDelivery.objects.filter(
        pk=delivery.pk, status=Status.PREPARED
    ).update(
        status=Status.SENDING,
        target=", ".join(targets)[:255],
        recipients=targets,
        error="",
        updated_at=timezone.now(),
    )
    if not claimed:
        delivery.refresh_from_db()
        return DispatchResult(
            rule.slug,
            delivery.status,
            targets=list(delivery.recipients or []),
            message="This notification was already handled. It was not sent again.",
            duplicate=True,
            delivery_id=delivery.pk,
        )

    def finish(status, *, error="", **extra):
        NotificationDelivery.objects.filter(pk=delivery.pk).update(
            status=status, error=error[:500], updated_at=timezone.now()
        )
        return DispatchResult(
            rule.slug,
            str(status),
            targets=targets,
            delivery_id=delivery.pk,
            **{"message": error, **extra},
        )

    if not targets:
        return finish(
            Status.FAILED,
            error=f"No {definition.noun} email recipients are configured in Django Admin.",
        )

    # Nothing before send_operational_email can have reached a mail server, so
    # any exception here is a definite failure.
    try:
        if message is None:
            message = definition.templates[rule.template_key].render(event)
        sender = resolve_operational_smtp_sender(event.actor)
    except Exception as exc:
        logger.exception("Could not prepare %s for rule %s", event.key, rule.slug)
        return finish(Status.FAILED, error=f"The email could not be prepared: {exc}")

    details = {
        **event.audit,
        "event_key": event.key,
        "rule": rule.slug,
        "recipients": targets,
    }
    if not sender["configured"]:
        record_operational_email_attempt(
            log_label=definition.log_label,
            status="failed",
            subject=message.subject,
            from_email="",
            recipient=", ".join(targets),
            smtp_username="",
            error_message=str(sender["error"]),
            details={
                **details,
                "error_type": "CredentialConfigurationError",
                "sender_source": sender["sender_source"],
            },
        )
        return finish(
            Status.FAILED,
            error=str(sender["error"]),
            sender_source=sender["sender_source"],
        )

    accepted, sent_count, error, outcome = send_operational_email(
        subject=message.subject,
        body=message.body,
        html_body=message.html_body or None,
        from_email=sender["from_email"],
        recipient=targets,
        log_label=definition.log_label,
        smtp_username=sender["smtp_username"],
        smtp_password=sender["smtp_password"],
        attempt_details=details,
        **({"images": message.images} if message.images else {}),
        **({"attachments": message.attachments} if message.attachments else {}),
    )
    if accepted:
        return finish(
            Status.SENT,
            message=(
                f"SMTP server accepted the {definition.noun} email to "
                f"{', '.join(targets)}."
            ),
            sent_count=sent_count,
            sender_source=sender["sender_source"],
        )
    if outcome.get("uncertain"):
        return finish(
            Status.UNCERTAIN,
            error=f"{error} {UNCERTAIN_NOTE}",
            sender_source=sender["sender_source"],
        )
    return finish(Status.FAILED, error=error, sender_source=sender["sender_source"])

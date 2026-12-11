"""Sale recording and isolated delivery through the operational SMTP system."""

import logging
import time
import uuid
from functools import partial
from ipaddress import ip_address
from urllib.parse import urlsplit

from accounts.services import resolve_operational_smtp_sender
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.db import OperationalError, connection, transaction
from django.db.models import F
from django.template.loader import render_to_string
from django.utils import timezone
from inventory.models import NotificationDelivery
from inventory.services.operational_email import (
    record_operational_email_attempt,
    send_operational_email,
)
from inventory.services.operational_notifications import (
    _create_delivery_once,
    _publish_ntfy,
)
from inventory.set_tag_models import SetTagEmailRecipient, SetTagItem, SetTagSale

logger = logging.getLogger(__name__)
LOG_LABEL = "CrossCut Set Tag sold email"


def external_link(value):
    """Only externally accessible HTTP(S) links belong in marketing emails."""
    if not value:
        return ""
    try:
        URLValidator(schemes=["https", "http"])(value)
        parts = urlsplit(value)
        host = (parts.hostname or "").lower()
        local_hosts = {
            str(h).split(":")[0].lower() for h in settings.ALLOWED_HOSTS if h != "*"
        }
        if (
            parts.username
            or parts.password
            or host in local_hosts
            or "." not in host
            or host.endswith((".local", ".lan", ".internal"))
            or any("crosscut" in label for label in host.split("."))
        ):
            return ""
        try:
            if not ip_address(host).is_global:
                return ""
        except ValueError:
            pass
        return value
    except (ValidationError, ValueError):
        return ""


def sale_context(item, quantity, remaining, user, note):
    return {
        "description": item.description,
        "item_number": item.item_number,
        "color": item.color,
        "ebms_po_number": item.ebms_po_number,
        "ebms_invoice_number": item.ebms_invoice_number,
        "discount_percent": (
            str(item.discount_percent) if item.discount_percent is not None else ""
        ),
        "quantity": quantity,
        "remaining": remaining,
        "sold_out": remaining == 0,
        "location": item.location,
        "vendor": item.vendor,
        "marketing_link": external_link(item.marketing_link)
        or external_link(item.collection.source_link if item.collection_id else ""),
        "sold_by": user.get_full_name() or user.get_username(),
        "sold_at": timezone.localtime().isoformat(),
        "note": note,
        "notify": item.notification_mode == SetTagItem.NotificationMode.EVERY_SALE
        or remaining == 0,
    }


def record_sale(*, item_id, quantity, user, submission_key, note=""):
    for attempt in range(5):
        try:
            return _record_sale_once(
                item_id=item_id,
                quantity=quantity,
                user=user,
                submission_key=submission_key,
                note=note,
            )
        except OperationalError as exc:
            if connection.vendor != "sqlite" or "locked" not in str(exc).lower():
                raise
            if attempt == 4:
                raise ValidationError(
                    "Another stock update is still being saved. Try recording this sale again."
                ) from exc
            # Retry after rolling back the entire transaction, releasing SQLite's
            # read snapshot before trying to upgrade to a writer again.
            time.sleep(0.025 * (2**attempt))


@transaction.atomic
def _record_sale_once(*, item_id, quantity, user, submission_key, note=""):
    if not user.is_authenticated:
        raise ValidationError("Sign in to record a sale.")
    if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 1:
        raise ValidationError("Enter a whole quantity of at least 1.")
    item = (
        SetTagItem.objects.select_for_update()
        .select_related("collection")
        .get(pk=item_id)
    )
    previous = SetTagSale.objects.filter(submission_key=submission_key).first()
    if previous:
        if (
            previous.item_id,
            previous.quantity,
            previous.sold_by_id,
            previous.note,
        ) != (item.pk, quantity, user.pk, note):
            raise ValidationError("This sale submission has already been used.")
        return previous
    if not item.quantity_confirmed:
        raise ValidationError(
            "Confirm this item's stock count before recording a sale."
        )
    if not SetTagItem.objects.filter(
        pk=item.pk, quantity_available__gte=quantity
    ).update(
        quantity_available=F("quantity_available") - quantity,
        updated_at=timezone.now(),
    ):
        raise ValidationError(
            "Not enough stock remains. Refresh and check the quantity."
        )
    item.refresh_from_db(fields=["quantity_available"])
    sale = SetTagSale.objects.create(
        item=item,
        quantity=quantity,
        remaining_quantity=item.quantity_available,
        sold_by=user,
        submission_key=submission_key,
        note=note,
        notification_context=sale_context(
            item, quantity, item.quantity_available, user, note
        ),
    )
    transaction.on_commit(partial(deliver_sale_safely, sale.pk))
    return sale


def deliver_sale_safely(sale_id):
    try:
        return send_sale_notification(
            SetTagSale.objects.select_related("sold_by").get(pk=sale_id)
        )
    except Exception:
        # Committed stock and history must survive transport/configuration errors.
        logger.exception("Set Tag sale %s notification failed", sale_id)
        return None


def send_item_test_email(item, *, user):
    """Preview the workflow before recording any real sales; write no stock/history."""
    remaining = max(item.quantity_available - 1, 0)
    sample = SetTagSale(
        item=item,
        sold_by=user,
        quantity=1,
        remaining_quantity=remaining,
        notification_context=sale_context(
            item, 1, remaining, user, "Test notification"
        ),
    )
    return send_sale_notification(sample, is_test=True)


def send_sale_notification(sale, *, is_test=False):
    context = dict(sale.notification_context)
    context["is_test"] = is_test
    targets = (
        [settings.CROSSCUT_SMTP_TEST_RECIPIENT]
        if is_test
        else list(SetTagEmailRecipient.objects.values_list("email", flat=True))
    )
    event_key = f"set_tag_test:{uuid.uuid4()}" if is_test else f"set_tag_sold:{sale.pk}"
    title = ("SOLD OUT: " if context["sold_out"] else "Sold: ") + context["description"]
    if not context["sold_out"]:
        title += f", {context['remaining']} remaining"
    title = ("TEST - " if is_test else "") + title
    # Description may contain pasted line breaks. Email subjects cannot.
    title = " ".join(title.splitlines())[:240]
    body = render_to_string("emails/set_tag_sold.txt", context)
    delivery, _ = _create_delivery_once(
        event_key=event_key,
        event_type=NotificationDelivery.EventType.SET_TAG_SOLD,
        channel=NotificationDelivery.Channel.EMAIL,
        status=NotificationDelivery.Status.PREPARED,
        target=", ".join(targets)[:255],
    )
    # Claim only an unstarted or explicitly failed attempt. SENT/SENDING never resend.
    claimed = NotificationDelivery.objects.filter(
        pk=delivery.pk,
        status__in=[
            NotificationDelivery.Status.PREPARED,
            NotificationDelivery.Status.FAILED,
        ],
    ).update(
        status=NotificationDelivery.Status.SENDING, error="", updated_at=timezone.now()
    )
    if not claimed:
        delivery.refresh_from_db()
        return delivery
    if not context.get("notify", True) and not is_test:
        delivery.status = NotificationDelivery.Status.SKIPPED
        delivery.error = "Sold-out-only item; stock remains."
        delivery.save(update_fields=["status", "error", "updated_at"])
        return delivery
    try:
        _publish_ntfy(
            event_key=event_key,
            event_type=NotificationDelivery.EventType.SET_TAG_SOLD,
            title=title,
            message=body,
            priority="low",
            is_test=is_test,
        )
    except Exception:
        logger.exception("Set Tag ntfy mirror failed for %s", event_key)
    error = ""
    accepted = False
    try:
        sender = resolve_operational_smtp_sender(sale.sold_by)
        if not targets:
            error = "No Set Tag Email Recipients are configured in Django Admin."
        elif not sender["configured"]:
            error = str(sender["error"])
        if error:
            record_operational_email_attempt(
                log_label=LOG_LABEL,
                status="failed",
                subject=title,
                from_email="",
                recipient=", ".join(targets),
                smtp_username="",
                error_message=error,
                details={
                    "event_key": event_key,
                    "sale_id": sale.pk,
                    "is_test": is_test,
                },
            )
        else:
            accepted, count, error, _ = send_operational_email(
                subject=title,
                body=body,
                html_body=render_to_string("emails/set_tag_sold.html", context),
                from_email=sender["from_email"],
                recipient=targets,
                log_label=LOG_LABEL,
                smtp_username=sender["smtp_username"],
                smtp_password=sender["smtp_password"],
                attempt_details={
                    "event_key": event_key,
                    "sale_id": sale.pk,
                    "is_test": is_test,
                },
            )
            accepted = accepted and count > 0
            if not accepted and not error:
                error = "SMTP did not accept the message."
    except Exception as exc:
        logger.exception("Set Tag email delivery failed for %s", event_key)
        error = str(exc)
    delivery.status = (
        NotificationDelivery.Status.SENT
        if accepted
        else NotificationDelivery.Status.FAILED
    )
    delivery.target = ", ".join(targets)[:255]
    delivery.error = error[:500]
    delivery.save(update_fields=["status", "target", "error", "updated_at"])
    return delivery

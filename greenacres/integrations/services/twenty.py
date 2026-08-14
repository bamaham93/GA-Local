from __future__ import annotations

import json
import logging
from datetime import timedelta
from typing import Any

import requests
from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from integrations.models import TwentySyncEvent

logger = logging.getLogger(__name__)


class TwentySyncConfigurationError(Exception):
    """Raised when Twenty sync delivery has not been configured."""


def _iso(value) -> str:
    if value is None:
        return ""
    return value.isoformat()


def _label(value) -> str:
    if value is None:
        return ""
    return str(value)


def _load_fields(load) -> dict[str, Any]:
    return {
        "year": load.year,
        "loadNumber": load.load_number,
        "pickupDate": _iso(load.pickup_date),
        "receivedDate": _iso(load.received_date),
        "notes": load.notes or "",
    }


def _shed_fields(shed) -> dict[str, Any]:
    return {
        "serial": shed.serial or "",
        "customerCode": shed.customer_code or "",
        "width": shed.width,
        "length": shed.length,
        "styleCode": shed.style,
        "style": shed.get_style_display(),
        "ned": bool(shed.NED),
        "sidingPainted": bool(shed.siding_painted),
        "lpSmartSiding": bool(shed.lp_smart_siding),
        "sidingColor": shed.get_siding_color_display(),
        "trimColor": shed.get_trim_color_display(),
        "roofingColor": shed.get_roofing_color_display(),
        "statusCode": shed.status,
        "status": shed.get_status_display(),
        "checklistType": shed.checklist_type,
        "loadId": str(shed.load_id or ""),
        "loadLabel": _label(shed.load),
        "orderDate": _iso(shed.order_date),
        "pickupDate": _iso(shed.pickup_date),
        "storeId": str(shed.store_id or ""),
        "storeLabel": _label(shed.store),
        "notes": shed.notes or "",
        "websiteUrl": shed.website_url or "",
        "websiteImageUrl": shed.website_image_url or "",
        "isKit": bool(shed.is_kit),
        "containedInShedId": str(shed.contained_in_shed_id or ""),
        "containedInShedLabel": _label(shed.contained_in_shed),
    }


def _shade_structure_fields(structure) -> dict[str, Any]:
    return {
        "serial": structure.serial or "",
        "customerCode": structure.customer_code or "",
        "width": structure.width,
        "length": structure.length,
        "structureStyleCode": structure.structure_style,
        "structureStyle": structure.get_structure_style_display(),
        "shapeCode": structure.shape,
        "shape": structure.get_shape_display(),
        "orderDate": _iso(structure.order_date),
        "checklistType": structure.checklist_type,
        "kit": bool(structure.kit),
        "kitWidth": structure.kit_width or "",
        "kitLength": structure.kit_length or "",
        "containedInShedId": str(structure.contained_in_shed_id or ""),
        "containedInShedLabel": _label(structure.contained_in_shed),
        "loadId": str(structure.load_id or ""),
        "loadLabel": _label(structure.load),
        "storeId": str(structure.store_id or ""),
        "storeLabel": _label(structure.store),
    }


def _extra_load_item_fields(item) -> dict[str, Any]:
    contained_sheds = list(item.contained_in_sheds.all())
    return {
        "name": item.name,
        "categoryCode": item.category,
        "category": item.get_category_display(),
        "checklistType": item.checklist_type,
        "serial": item.serial or "",
        "width": item.width or "",
        "length": item.length or "",
        "notes": item.notes or "",
        "loadId": str(item.load_id or ""),
        "loadLabel": _label(item.load),
        "storeId": str(item.store_id or ""),
        "storeLabel": _label(item.store),
        "containedInShedIds": json.dumps(
            [str(shed.pk) for shed in contained_sheds]
        ),
        "containedInShedLabels": json.dumps(
            [_label(shed) for shed in contained_sheds]
        ),
        "onDeck": item.on_deck,
    }


def _object_type(instance) -> str:
    return {
        "inventory.TruckLoad": "truckLoad",
        "inventory.Shed": "shed",
        "inventory.ShadeStructure": "shadeStructure",
        "inventory.ExtraLoadItem": "extraLoadItem",
    }[instance._meta.label]


def is_tracked_twenty_model(model_or_instance) -> bool:
    label = model_or_instance._meta.label
    return label in {
        "inventory.TruckLoad",
        "inventory.Shed",
        "inventory.ShadeStructure",
        "inventory.ExtraLoadItem",
    }


def build_twenty_payload(instance, action: str, event_id) -> dict[str, Any]:
    serializers = {
        "inventory.TruckLoad": _load_fields,
        "inventory.Shed": _shed_fields,
        "inventory.ShadeStructure": _shade_structure_fields,
        "inventory.ExtraLoadItem": _extra_load_item_fields,
    }
    source_model = instance._meta.label
    object_id = str(instance.pk)
    source_type = _object_type(instance)
    return {
        "eventId": str(event_id),
        "source": "crosscut",
        "action": action,
        "sourceModel": source_model,
        "sourceObjectType": source_type,
        "sourceObjectId": object_id,
        "externalId": f"crosscut:{source_model}:{object_id}",
        "label": _label(instance),
        "occurredAt": timezone.now().isoformat(),
        "data": serializers[source_model](instance),
    }


def queue_twenty_sync(instance, action: str) -> TwentySyncEvent | None:
    if not getattr(settings, "TWENTY_SYNC_ENABLED", True):
        return None
    if not is_tracked_twenty_model(instance):
        return None

    event = TwentySyncEvent(
        source_content_type=ContentType.objects.get_for_model(
            instance.__class__, for_concrete_model=False
        ),
        source_model=instance._meta.label,
        source_object_id=str(instance.pk),
        source_label=_label(instance)[:255],
        action=action,
    )
    event.payload = build_twenty_payload(instance, action, event.event_id)
    event.save()
    return event


def queue_twenty_sync_on_commit(instance, action: str) -> None:
    if not getattr(settings, "TWENTY_SYNC_ENABLED", True):
        return
    if not is_tracked_twenty_model(instance):
        return

    try:
        content_type = ContentType.objects.get_for_model(
            instance.__class__, for_concrete_model=False
        )
        source_model = instance._meta.label
        source_object_id = str(instance.pk)
        source_label = _label(instance)[:255]
        event_id = TwentySyncEvent._meta.get_field("event_id").get_default()
        payload = build_twenty_payload(instance, action, event_id)
    except Exception:
        logger.exception("Failed to serialize Twenty sync event for %s", instance)
        return

    def _create_event():
        try:
            TwentySyncEvent.objects.create(
                event_id=event_id,
                source_content_type=content_type,
                source_model=source_model,
                source_object_id=source_object_id,
                source_label=source_label,
                action=action,
                payload=payload,
            )
        except Exception:
            logger.exception(
                "Failed to queue Twenty sync event for %s:%s",
                source_model,
                source_object_id,
            )

    transaction.on_commit(_create_event)


class TwentyWebhookClient:
    def __init__(self, webhook_url: str | None = None, timeout: float | None = None):
        self.webhook_url = (webhook_url or settings.TWENTY_SYNC_WEBHOOK_URL).strip()
        self.timeout = timeout or settings.TWENTY_SYNC_TIMEOUT_SECONDS

    def send(self, event: TwentySyncEvent):
        if not self.webhook_url:
            raise TwentySyncConfigurationError(
                "TWENTY_SYNC_WEBHOOK_URL is not configured."
            )

        headers = {
            "Content-Type": "application/json",
            "User-Agent": "CrossCut-TwentySync/1.0",
            "X-CrossCut-Event-Id": str(event.event_id),
            "X-CrossCut-Source-Model": event.source_model,
            "X-CrossCut-Action": event.action,
        }
        secret = getattr(settings, "TWENTY_SYNC_WEBHOOK_SECRET", "")
        if secret:
            headers["X-CrossCut-Sync-Secret"] = secret

        response = requests.post(
            self.webhook_url,
            json=event.payload,
            headers=headers,
            timeout=self.timeout,
        )
        response.raise_for_status()
        return response


def _retry_at(attempts: int):
    delay_seconds = min(
        settings.TWENTY_SYNC_MAX_RETRY_DELAY_SECONDS,
        settings.TWENTY_SYNC_RETRY_BASE_SECONDS * (2 ** max(attempts, 0)),
    )
    return timezone.now() + timedelta(seconds=delay_seconds)


def due_twenty_sync_events(limit: int = 100):
    now = timezone.now()
    return (
        TwentySyncEvent.objects.filter(
            status__in=[
                TwentySyncEvent.Status.PENDING,
                TwentySyncEvent.Status.FAILED,
            ]
        )
        .filter(Q(next_attempt_at__isnull=True) | Q(next_attempt_at__lte=now))
        .order_by("created_at", "pk")[:limit]
    )


def deliver_due_twenty_sync_events(
    *,
    limit: int = 100,
    dry_run: bool = False,
    client: TwentyWebhookClient | None = None,
) -> dict[str, int]:
    stats = {"sent": 0, "failed": 0, "skipped": 0}
    events = list(due_twenty_sync_events(limit=limit))
    if dry_run:
        stats["skipped"] = len(events)
        return stats

    client = client or TwentyWebhookClient()
    for index, event in enumerate(events):
        try:
            client.send(event)
        except TwentySyncConfigurationError:
            raise
        except Exception as exc:
            logger.warning("Twenty sync delivery failed for %s: %s", event.pk, exc)
            event.mark_failed(str(exc), _retry_at(event.attempts))
            stats["failed"] += 1
            stats["skipped"] += len(events) - index - 1
            break

        event.mark_sent()
        stats["sent"] += 1

    return stats


from __future__ import annotations

from collections import defaultdict
from typing import Iterable

from django.contrib.contenttypes.models import ContentType
from django.db.models import Model
from django.utils import timezone


DUPLICATE_SERIAL_CATEGORY_PREFIX = "duplicate_serial"


def normalize_serial(serial: str | None) -> str:
    return (serial or "").strip().upper()


def duplicate_serial_conflicts(obj: Model) -> list[Model]:
    serial = normalize_serial(getattr(obj, "serial", ""))
    if not serial:
        return []

    conflicts = []
    for model in _serial_models():
        qs = model.objects.filter(serial__iexact=serial).order_by("serial", "pk")
        if isinstance(obj, model) and obj.pk:
            qs = qs.exclude(pk=obj.pk)
        conflicts.extend(qs)
    return conflicts


def annotate_duplicate_serial_conflicts(objects: Iterable[Model]) -> list[Model]:
    objects = list(objects)
    serials = {
        normalize_serial(getattr(obj, "serial", ""))
        for obj in objects
        if normalize_serial(getattr(obj, "serial", ""))
    }
    if not serials:
        for obj in objects:
            obj.duplicate_serial_conflicts = []
        return objects

    groups = _objects_by_serial(serials)
    for obj in objects:
        serial = normalize_serial(getattr(obj, "serial", ""))
        obj.duplicate_serial_conflicts = [
            other for other in groups.get(serial, []) if not _same_object(obj, other)
        ]
    return objects


def sync_duplicate_serial_notifications(
    obj: Model,
    *,
    previous_serial: str | None = None,
) -> None:
    serials = {
        serial
        for serial in {
            normalize_serial(getattr(obj, "serial", "")),
            normalize_serial(previous_serial),
        }
        if serial
    }
    affected = []
    if obj.pk:
        affected.append(obj)
    for serial in serials:
        for group_obj in _objects_by_serial({serial}).get(serial, []):
            if not any(_same_object(group_obj, existing) for existing in affected):
                affected.append(group_obj)

    for affected_obj in affected:
        _sync_object_notification(affected_obj)


def _sync_object_notification(obj: Model) -> None:
    from notifications.models import Notification
    from notifications.services import NotificationService

    category = _category_for(obj)
    content_type = ContentType.objects.get_for_model(obj)
    existing_qs = Notification.objects.filter(
        dismissed=False,
        category=category,
        content_type=content_type,
        object_id=obj.pk,
    )
    conflicts = duplicate_serial_conflicts(obj)
    if not conflicts:
        existing_qs.update(dismissed=True, dismissed_at=timezone.now())
        return

    message = _message_for(obj, conflicts)
    existing = existing_qs.first()
    if existing:
        if (
            existing.message != message
            or existing.severity != Notification.Severity.WARNING
        ):
            existing.message = message
            existing.severity = Notification.Severity.WARNING
            existing.save(update_fields=["message", "severity"])
        return

    NotificationService.create(
        message=message,
        severity=Notification.Severity.WARNING,
        category=category,
        context_object=obj,
    )


def _objects_by_serial(serials: set[str]) -> dict[str, list[Model]]:
    groups = defaultdict(list)
    if not serials:
        return groups

    for model in _serial_models():
        for serial in serials:
            for obj in model.objects.filter(serial__iexact=serial).order_by(
                "serial", "pk"
            ):
                groups[normalize_serial(obj.serial)].append(obj)
    return groups


def _serial_models():
    from inventory.models import ShadeStructure, Shed

    return (Shed, ShadeStructure)


def _same_object(left: Model, right: Model) -> bool:
    return left._meta.label_lower == right._meta.label_lower and left.pk == right.pk


def _category_for(obj: Model) -> str:
    return f"{DUPLICATE_SERIAL_CATEGORY_PREFIX}_{obj._meta.model_name}_{obj.pk}"


def _message_for(obj: Model, conflicts: list[Model]) -> str:
    conflict_list = ", ".join(_label_for(conflict) for conflict in conflicts)
    return (
        f"{_label_for(obj)} has duplicate serial {normalize_serial(obj.serial)}. "
        f"Also used by {conflict_list}. Review and change one of the serial numbers."
    )


def _label_for(obj: Model) -> str:
    if obj._meta.model_name == "shed":
        return f"Shed {obj.serial}"
    if obj._meta.model_name == "shadestructure":
        return f"Shade structure {obj.serial}"
    return str(obj)

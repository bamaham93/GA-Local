"""Whole-item transitions. Save the change and its history in one transaction."""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from inventory.models import ExtraLoadItem, ExtraLoadItemActivity, TruckLoad


def snapshot(item):
    if not item or not item.pk:
        return {}
    state = {
        field.name: str(getattr(item, field.name) or "")
        for field in item._meta.fields
        if field.name not in {"id", "revision", "imported_text", "load"}
    }
    estimate = getattr(item, "pallet_estimate", None)
    state["actual pallets"] = estimate.pallets_received if estimate else None
    state["load"] = str(item.load) if item.load_id else "Unassigned"
    state["load_id"] = item.load_id
    state["inside"] = ", ".join(
        sorted(str(s.serial) for s in item.contained_in_sheds.all())
    )
    return state


def log_change(item, before, user, action, source, reason=""):
    after = snapshot(item)
    changes = {
        key: [before.get(key, ""), value]
        for key, value in after.items()
        if key != "load_id"
        and before.get(key, "") != value
        and (before or value is not None)
    }
    if changes or before.get("load_id") != item.load_id:
        ExtraLoadItemActivity.objects.create(
            item=item,
            actor=user,
            action=action,
            source=source,
            reason=reason,
            previous_load_id=before.get("load_id"),
            new_load_id=item.load_id,
            changes=changes,
        )


def validate_loads(ids, user):
    from delivery.services.load_lifecycle import validate_assignment

    for load in TruckLoad.objects.filter(pk__in=set(ids), received_date__isnull=True):
        validate_assignment(load, user)


@transaction.atomic
def save_form(form, user, before=None, source="CrossCut", imported_text=""):
    item = form.save(commit=False)
    before = before or {}
    if item.load_id and item.load_id != before.get("load_id"):
        if (
            not TruckLoad.objects.select_for_update()
            .filter(pk=item.load_id, received_date__isnull=True)
            .exists()
        ):
            raise ValidationError("This load has already arrived. Select an open load.")
    if imported_text:
        item.imported_text = imported_text
    item.revision += 1
    fields = set(form.changed_data) - {"contained_in_sheds"}
    item.save(update_fields=fields | {"revision"} if before else None)
    form.save_m2m()
    log_change(item, before, user, "Edited" if before else "Created", source)
    validate_loads([before.get("load_id"), item.load_id], user)
    return item


def receive(item, user, source, quantity=None, reason=""):
    before = snapshot(item)
    if item.cancelled:
        raise ValidationError("Restore the cancelled item before receiving it.")
    if not item.is_received:
        item.received_at = timezone.now()
        item.received_by = user
    elif quantity is None or quantity == item.received_quantity:
        return
    if quantity is not None:
        item.received_quantity = quantity
    item.revision += 1
    item.save(
        update_fields=["received_at", "received_by", "received_quantity", "revision"]
    )
    log_change(
        item,
        before,
        user,
        "Received" if not before["received_at"] else "PO updated",
        source,
        reason,
    )


@transaction.atomic
def apply_action(
    ids, action, user, *, destination=None, reason="", revisions=None, source="CrossCut"
):
    items = list(
        ExtraLoadItem.objects.select_for_update().filter(pk__in=ids).order_by("pk")
    )
    if not items or len(items) != len(set(ids)):
        raise ValidationError("Select existing items.")
    if len(reason) > 240:
        raise ValidationError("Keep the reason under 241 characters.")
    loads = {item.load_id for item in items}
    if action == "move":
        if (
            not destination
            or not TruckLoad.objects.select_for_update()
            .filter(pk=destination.pk, received_date__isnull=True)
            .exists()
        ):
            raise ValidationError("Choose an open load.")
        loads.add(destination.pk)
    for item in items:
        if revisions is not None and revisions.get(item.pk) != item.revision:
            raise ValidationError(f"{item} changed. Refresh before trying again.")
        if action == "receive" and item.outstanding:
            receive(item, user, source, reason=reason)
            continue
        before = snapshot(item)
        if action in {"move", "unassign", "cancel"} and item.outstanding:
            target = destination if action == "move" else None
            if action != "cancel" and item.load_id == getattr(target, "pk", None):
                continue
            item.load = target
            item.cancelled = action == "cancel"
            item.contained_in_sheds.clear()
            fields = ["load", "cancelled"]
            label = {
                "move": "Moved" if before["load_id"] else "Assigned",
                "unassign": "Unassigned",
                "cancel": "Cancelled",
            }[action]
        elif action == "reopen" and item.is_received:
            item.received_at = item.received_by = item.received_quantity = None
            fields = ["received_at", "received_by", "received_quantity"]
            label = "Receipt reversed"
        elif action == "restore" and item.cancelled:
            item.cancelled = False
            fields = ["cancelled"]
            label = "Restored"
        else:
            raise ValidationError(f"{item} is no longer eligible for this action.")
        item.revision += 1
        item.save(update_fields=fields + ["revision"])
        log_change(item, before, user, label, source, reason)
    validate_loads(loads, user)
    return items

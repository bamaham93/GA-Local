# inventory/services/shed_transitions.py
"""
Service layer for Shed status-transition workflows.

Business rules that span more than a single model save live here so
that views stay thin.  Model-level side effects (audit logging,
marketing emails, load auto-close) are handled by the @hook decorators
on Shed/TruckLoad in models.py.
"""
from __future__ import annotations

from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django.utils import timezone

from inventory.models import (
    ChecklistTemplate,
    ChecklistTemplateAssignment,
    ChecklistVariant,
    Shed,
    TruckLoad,
)


def _determine_receive_status(shed: Shed) -> str:
    """GAGA customer code → Inventory; anything else → Sold."""
    code = (shed.customer_code or "").strip().upper()
    return Shed.Status.INVENTORY if code == "GAGA" else Shed.Status.SOLD


def _assign_stock_shed_checklist_if_missing(shed: Shed, user) -> None:
    if shed.status != Shed.Status.INVENTORY or not shed.style:
        return

    template = ChecklistTemplate.objects.filter(
        target_type=ChecklistTemplate.TargetType.SHED,
        category_key=shed.style,
        checklist_type=ChecklistVariant.STOCK_SHED,
        is_active=True,
    ).first()
    if not template:
        return

    content_type = ContentType.objects.get_for_model(Shed)
    ChecklistTemplateAssignment.objects.get_or_create(
        template=template,
        content_type=content_type,
        object_id=shed.id,
        defaults={"created_by": user},
    )


def receive_shed(shed: Shed, user) -> None:
    """
    Receive a single ORDERED shed.

    Applies GAGA routing (GAGA → Inventory, others → Sold) and saves.
    The @hook on Shed.status handles audit logging and, if this is the
    last ordered shed on its load, auto-marking the load as received.
    """
    shed.status = _determine_receive_status(shed)
    shed._status_changed_by = user
    shed.save(update_fields=["status"])
    _assign_stock_shed_checklist_if_missing(shed, user)


def receive_load(load: TruckLoad, user) -> tuple[int, str]:
    """
    Receive an entire truck load at once.

    Marks the load received (respecting the DB constraint that
    received_date >= pickup_date), then applies receive_shed() to every
    ORDERED or TO_ORDER shed on the load.  TO_ORDER sheds are included
    because they can be assigned to a load before being formally moved to
    ORDERED status, and should still be received when the load arrives.

    Returns (received_count, received_date_str) for use in flash messages.
    """
    today = timezone.now().date()
    if load.pickup_date and load.pickup_date > today:
        received_date = load.pickup_date
    else:
        received_date = today

    load.received_date = received_date
    load.current_lane = None
    load.lane_updated_at = timezone.now()
    load.save(update_fields=["received_date", "current_lane", "lane_updated_at"])

    pending_sheds = Shed.objects.filter(
        Q(load=load) | Q(contained_in_shed__load=load),
        status__in=[Shed.Status.ORDERED, Shed.Status.TO_ORDER],
    ).select_related("contained_in_shed")
    received_count = 0
    for shed in pending_sheds:
        receive_shed(shed, user)
        received_count += 1

    return received_count, received_date.strftime("%B %d, %Y")

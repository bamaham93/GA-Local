"""Recent-work lookups for the MCP: truck loads, sheds and extra load items.

Each function returns plain dicts. "Recent" always means a rolling window of
``days`` back from today, plus anything still open that needs attention.
Every record carries an ``attention`` list of plain-English flags so an
assistant can lead with what needs action.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import F, OuterRef, Q, Subquery
from django.db.models.functions import Trim, Upper
from django.utils import timezone
from inventory.models import (
    ExtraLoadItem,
    Shed,
    ShedStatusLog,
    TruckLoad,
)

GAGA_CODE = "GAGA"
# A load picked up this long ago and still not received is worth a nudge.
OVERDUE_RECEIVE_DAYS = 14
# Stock sitting in inventory this long is called out as aged.
AGED_INVENTORY_DAYS = 120


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def is_stock_code(customer_code: str | None) -> bool:
    """Stock sheds are the ones coded to GAGA (Green Acres' own stock)."""
    return (customer_code or "").strip().upper() == GAGA_CODE


def sale_kind(sale_type: str | None, previous_status: str | None) -> str:
    """Classify a sale as ``stock_sale`` or ``customer_order``.

    Prefers the shed's explicit ``sale_type`` (when the field exists and has
    been set); otherwise infers from the status log: a shed that went
    Inventory -> Sold was a stock sale, anything else was a customer order.
    """
    if sale_type == "stock":
        return "stock_sale"
    if sale_type == "customer_order":
        return "customer_order"
    return (
        "stock_sale" if previous_status == Shed.Status.INVENTORY else "customer_order"
    )


# Older checkouts predate Shed.sale_type; the MCP works with or without it.
HAS_SALE_TYPE = any(f.name == "sale_type" for f in Shed._meta.get_fields())


def load_label(load: TruckLoad | None) -> str | None:
    return f"{load.year} Load #{load.load_number}" if load else None


def _iso(value) -> str | None:
    return value.isoformat() if value else None


def _clean(label) -> str:
    return str(label).strip()


def recent_load_q(today: date, days: int, prefix: str = "") -> Q:
    """Loads touched in the last ``days`` days, scheduled ahead, or undated this year.

    Mirrors the REST API's rolling window so the MCP and API agree on what
    "recent" means.
    """
    cutoff = today - timedelta(days=days)
    p = prefix
    return (
        Q(**{f"{p}pickup_date__gte": cutoff})
        | Q(**{f"{p}order_date__gte": cutoff})
        | Q(**{f"{p}received_date__gte": cutoff})
        | Q(
            **{
                f"{p}pickup_date__isnull": True,
                f"{p}order_date__isnull": True,
                f"{p}received_date__isnull": True,
                f"{p}year__gte": today.year,
            }
        )
    )


def load_stage(load: TruckLoad, today: date) -> str:
    if load.received_date:
        return "received"
    if load.pickup_date and load.pickup_date <= today:
        return "picked_up_awaiting_receipt"
    if load.ordered:
        return "ordered"
    return "planning"


def shed_description(shed: Shed) -> str:
    siding = "painted" if shed.siding_painted else "vinyl"
    return f"{shed.width}x{shed.length} {shed.get_style_display()} ({siding})"


def _color(shed: Shed, field: str) -> str | None:
    if not getattr(shed, field):
        return None
    return _clean(getattr(shed, f"get_{field}_display")())


def shed_brief(shed: Shed) -> dict:
    return {
        "serial": shed.serial,
        "kind": "stock" if is_stock_code(shed.customer_code) else "customer",
        "customer_code": shed.customer_code or None,
        "description": shed_description(shed),
        "status": shed.get_status_display(),
        "siding_color": _color(shed, "siding_color"),
        "trim_color": _color(shed, "trim_color"),
        "roofing_color": _color(shed, "roofing_color"),
        "order_date": _iso(shed.order_date),
        "pickup_date": _iso(shed.pickup_date),
    }


# ---------------------------------------------------------------------------
# Truck loads
# ---------------------------------------------------------------------------


def recent_truck_loads(days: int, limit: int, include_received: bool) -> dict:
    today = timezone.localdate()
    qs = TruckLoad.objects.filter(recent_load_q(today, days))
    if not include_received:
        qs = qs.filter(received_date__isnull=True)
    qs = qs.select_related("current_lane").prefetch_related(
        "shed_set", "extra_load_items", "shade_structures"
    )
    total = qs.count()
    loads = list(qs.order_by("-year", "-load_number")[:limit])

    contained = defaultdict(list)
    if loads:
        for shed in Shed.objects.filter(
            contained_in_shed__load__in=loads
        ).select_related("contained_in_shed"):
            contained[shed.contained_in_shed.load_id].append(shed)

    return {
        "window_days": days,
        "as_of": today.isoformat(),
        "matching_loads": total,
        "returned": len(loads),
        "loads": [
            _load_dict(load, contained.get(load.pk, []), today) for load in loads
        ],
    }


def _load_dict(load: TruckLoad, contained: list[Shed], today: date) -> dict:
    sheds = list(load.shed_set.all())
    extras = list(load.extra_load_items.all())
    shades = list(load.shade_structures.all())
    by_status: dict[str, int] = defaultdict(int)
    for shed in sheds:
        by_status[shed.get_status_display()] += 1

    stock = sum(1 for s in sheds if is_stock_code(s.customer_code))
    open_extras = [e for e in extras if not e.is_received]

    attention: list[str] = []
    to_order = sum(1 for s in sheds if s.status == Shed.Status.TO_ORDER)
    still_ordered = sum(1 for s in sheds if s.status == Shed.Status.ORDERED)
    if load.received_date:
        if still_ordered:
            attention.append(
                f"Load is received but {still_ordered} shed(s) are still marked Ordered."
            )
        if open_extras:
            attention.append(
                f"Load is received but {len(open_extras)} extra load item(s) are not marked received."
            )
    else:
        if load.pickup_date and (today - load.pickup_date).days > OVERDUE_RECEIVE_DAYS:
            attention.append(
                f"Picked up {(today - load.pickup_date).days} days ago and still not received."
            )
        if load.ordered and not load.pickup_date:
            attention.append("Marked ordered but has no pickup date.")
        if load.ordered and not load.order_date:
            attention.append("Marked ordered but has no order date.")
        if load.ordered and to_order:
            attention.append(
                f"{to_order} shed(s) are still To Order on an ordered load."
            )
        if not load.ordered and load.pickup_date:
            attention.append("Has a pickup date but is not marked ordered.")
        if not sheds and not extras and not shades and not contained:
            attention.append(
                "Load is empty (no sheds, extra items or shade structures)."
            )

    return {
        "label": load_label(load),
        "id": load.pk,
        "stage": load_stage(load, today),
        "ordered": load.ordered,
        "order_date": _iso(load.order_date),
        "pickup_date": _iso(load.pickup_date),
        "received_date": _iso(load.received_date),
        "days_until_pickup": (
            (load.pickup_date - today).days
            if load.pickup_date and not load.received_date
            else None
        ),
        "lane": load.current_lane.label if load.current_lane else None,
        "notes": load.notes or None,
        "counts": {
            "sheds": len(sheds),
            "stock_sheds": stock,
            "customer_sheds": len(sheds) - stock,
            "sheds_by_status": dict(by_status),
            "contained_kit_sheds": len(contained),
            "extra_load_items_open": len(open_extras),
            "extra_load_items_received": len(extras) - len(open_extras),
            "shade_structures": len(shades),
        },
        "sheds": [shed_brief(s) for s in sheds],
        "attention": attention,
    }


# ---------------------------------------------------------------------------
# Sheds
# ---------------------------------------------------------------------------


def recent_sheds(
    days: int,
    limit: int,
    statuses: list[str] | None,
    kind: str,
    only_needing_attention: bool,
) -> dict:
    today = timezone.localdate()
    now = timezone.now()
    cutoff_date = today - timedelta(days=days)
    cutoff_dt = now - timedelta(days=days)

    latest_log = ShedStatusLog.objects.filter(shed=OuterRef("pk")).order_by(
        "-timestamp"
    )
    qs = Shed.objects.annotate(
        last_status_change=Subquery(latest_log.values("timestamp")[:1]),
        previous_status=Subquery(latest_log.values("old_status")[:1]),
        code_normalized=Upper(Trim("customer_code")),
    ).select_related("load", "contained_in_shed")

    if statuses:
        qs = qs.filter(status__in=statuses)
    else:
        qs = qs.exclude(status=Shed.Status.WISH_LIST)

    # Recent signal: any date or status change in the window, or still in
    # the open pipeline (those always matter, however old).
    qs = qs.filter(
        Q(status__in=[Shed.Status.TO_ORDER, Shed.Status.ORDERED])
        | Q(order_date__gte=cutoff_date)
        | Q(pickup_date__gte=cutoff_date)
        | Q(last_status_change__gte=cutoff_dt)
    )
    if kind == "stock":
        qs = qs.filter(code_normalized=GAGA_CODE)
    elif kind == "customer":
        qs = qs.exclude(code_normalized=GAGA_CODE)

    rows = []
    for shed in qs.order_by(
        F("last_status_change").desc(nulls_last=True), "-order_date"
    )[: max(limit * 4, 200)]:
        record = _shed_dict(shed, today, now)
        if only_needing_attention and not record["attention"]:
            continue
        rows.append(record)

    return {
        "window_days": days,
        "as_of": today.isoformat(),
        "note": (
            "Includes everything still To Order or Ordered (however old) plus "
            "sheds with an order date, pickup date or status change in the window. "
            "Wish List sheds are excluded unless requested via status."
        ),
        "returned": min(len(rows), limit),
        "sheds": rows[:limit],
    }


def _shed_dict(shed: Shed, today: date, now) -> dict:
    data = shed_brief(shed)
    load = shed.load
    days_in_status = (
        (now - shed.last_status_change).days if shed.last_status_change else None
    )
    data.update(
        {
            "id": shed.pk,
            "load": load_label(load),
            "load_pickup_date": _iso(load.pickup_date) if load else None,
            "load_received_date": _iso(load.received_date) if load else None,
            "contained_in": (
                shed.contained_in_shed.serial if shed.contained_in_shed else None
            ),
            "status_changed_at": _iso(shed.last_status_change),
            "days_in_status": days_in_status,
        }
    )
    if shed.status == Shed.Status.SOLD:
        data["sale_type"] = sale_kind(
            getattr(shed, "sale_type", None), shed.previous_status
        )

    attention: list[str] = []
    in_pipeline = shed.status in (Shed.Status.TO_ORDER, Shed.Status.ORDERED)
    on_a_load = bool(load or shed.contained_in_shed_id)
    if in_pipeline and not on_a_load:
        attention.append(f"{shed.get_status_display()} but not assigned to any load.")
    if shed.status == Shed.Status.ORDERED and not shed.order_date:
        attention.append("Ordered but has no order date.")
    if load and shed.status == Shed.Status.ORDERED:
        if load.received_date:
            attention.append(
                "Its load was received but the shed is still marked Ordered."
            )
        elif (
            load.pickup_date and (today - load.pickup_date).days > OVERDUE_RECEIVE_DAYS
        ):
            attention.append(
                f"Load was picked up {(today - load.pickup_date).days} days ago; shed not received."
            )
    if (
        shed.status == Shed.Status.INVENTORY
        and days_in_status is not None
        and days_in_status >= AGED_INVENTORY_DAYS
    ):
        attention.append(f"Has been in inventory {days_in_status} days.")
    data["attention"] = attention
    return data


# ---------------------------------------------------------------------------
# Extra load items
# ---------------------------------------------------------------------------


def extra_load_items(days: int, limit: int, scope: str, load_id: int | None) -> dict:
    today = timezone.localdate()
    qs = ExtraLoadItem.objects.select_related(
        "load", "pallet_estimate", "manufacturer"
    ).prefetch_related("po_line_items", "contained_in_sheds")

    if load_id is not None:
        qs = qs.filter(load_id=load_id)
    else:
        scope_q = recent_load_q(today, days, prefix="load__")
        # Open items that are not on any load yet are always worth showing.
        qs = qs.filter(scope_q | Q(load__isnull=True, received_quantity__isnull=True))

    received_q = Q(received_quantity__gt=Decimal("0"))
    if scope == "open":
        qs = qs.exclude(received_q)
    elif scope == "received":
        qs = qs.filter(received_q)

    items = list(qs.order_by("load__pickup_date", "name")[:limit])
    return {
        "window_days": days,
        "as_of": today.isoformat(),
        "scope": scope,
        "returned": len(items),
        "items": [_extra_item_dict(item, today) for item in items],
    }


def _extra_item_dict(item: ExtraLoadItem, today: date) -> dict:
    load = item.load
    contained = list(item.contained_in_sheds.all())
    po_lines = list(item.po_line_items.all())
    is_open = not item.is_received

    attention: list[str] = []
    if is_open:
        if not load:
            attention.append("Not assigned to a load.")
        else:
            if load.received_date:
                attention.append(
                    "Its load was received but this item is not marked received."
                )
            elif (
                load.pickup_date
                and (today - load.pickup_date).days > OVERDUE_RECEIVE_DAYS
            ):
                attention.append(
                    f"Load was picked up {(today - load.pickup_date).days} days ago; item not received."
                )
        for line in po_lines:
            if line.eta_date and line.eta_date < today:
                attention.append(
                    f"PO line {line.sku} was due {(today - line.eta_date).days} days ago."
                )

    estimate = getattr(item, "pallet_estimate", None)
    return {
        "id": item.pk,
        "name": item.name,
        "category": item.get_category_display(),
        "serial": item.serial or None,
        "customer_code": item.customer_code or None,
        "kind": "stock" if is_stock_code(item.customer_code) else "customer",
        "size": f"{item.width}x{item.length}" if item.width and item.length else None,
        "vendor": item.manufacturer.name if item.manufacturer else None,
        "received": item.is_received,
        "received_quantity": (
            float(item.received_quantity) if item.received_quantity else None
        ),
        "load": load_label(load),
        "load_pickup_date": _iso(load.pickup_date) if load else None,
        "on_deck": is_open and not contained,
        "contained_in_sheds": [s.serial for s in contained],
        "po_lines": [
            {
                "sku": line.sku,
                "quantity": line.quantity,
                "vendor": line.vendor or None,
                "order_date": _iso(line.order_date),
                "eta_date": _iso(line.eta_date),
            }
            for line in po_lines
        ],
        "pallet_estimate": (
            {
                "likely": estimate.center_estimate,
                "low": estimate.low_bound,
                "high": estimate.high_bound,
                "received": estimate.pallets_received,
            }
            if estimate
            else None
        ),
        "notes": item.notes or None,
        "attention": attention,
    }

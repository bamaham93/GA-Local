"""
Read-only data snapshot for the offline viewer (issue #491, phase 1).

The offline viewer renders entirely from one snapshot stored on the phone.
This module builds that snapshot.  It is deliberately separate from
``OfflineSyncView`` and the writable REST serializers:

* It contains only the fields the viewer displays, with human-readable labels
  already resolved, so the phone needs no choice tables and holds no more
  customer data than it shows.
* It runs a fixed number of queries however many loads or sheds exist.
* It is scoped to a store, and never silently widens to all stores.

The payload is versioned.  ``schema_version`` says what shape this is;
``min_viewer_version`` is the oldest viewer able to read it.  A viewer that
does not understand either shows "update required" instead of guessing.

Nothing here writes to the database.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Iterable

from django.contrib.auth.models import User
from django.db.models import Q
from django.utils import timezone
from inventory.models import (
    ExtraLoadItem,
    ShadeStructure,
    Shed,
    ShedShipmentPart,
    TruckLoad,
)
from stores.helpers import get_default_store, is_management
from stores.models import Store

from .offline_reference import build_reference

# Bump SCHEMA_VERSION whenever the shape changes.  Bump MIN_VIEWER_VERSION only
# when an older viewer would misread the new shape (a removed or renamed field).
# Purely additive changes keep MIN_VIEWER_VERSION where it was.
SCHEMA_VERSION = 2
MIN_VIEWER_VERSION = 1

REASON_NO_STORE = "no_store_assigned"
DEFAULT_STORE_CODE = "marietta"


@dataclass(frozen=True)
class SnapshotScope:
    """Which data a user may carry offline, and why."""

    store: Any = None  # stores.Store or None
    all_stores: bool = False
    reason: str | None = None  # set when the snapshot is intentionally empty

    @property
    def is_empty(self) -> bool:
        return self.store is None and not self.all_stores

    def as_dict(self, user: User) -> dict:
        return {
            "user_id": user.pk,
            "store_id": self.store.pk if self.store else None,
            "store_name": self.store.name if self.store else None,
            "all_stores": self.all_stores,
            "reason": self.reason,
        }


def resolve_scope(user: User) -> SnapshotScope:
    """
    Decide what *user* may carry offline.

    * A user with a default store gets that store.
    * A user with no default store gets everything only if they are a
      superuser or in the Management group.
    * Anyone else defaults to Marietta (the home store), never to all stores.
      The store selectors used elsewhere fall back to "all stores" here; an
      offline copy on a personal phone is a bigger exposure, so this does not.
      If the Marietta store does not exist the snapshot is empty and flagged
      ``no_store_assigned``.
    """
    store = get_default_store(user)
    if store is not None:
        return SnapshotScope(store=store)
    if user.is_superuser or is_management(user):
        return SnapshotScope(all_stores=True)
    default = Store.objects.filter(code=DEFAULT_STORE_CODE).first()
    if default is not None:
        return SnapshotScope(store=default)
    return SnapshotScope(reason=REASON_NO_STORE)


def _store_filter(scope: SnapshotScope, field: str = "store") -> Q:
    """
    Items for the scoped store plus items with no store assigned.

    ``store`` is nullable on sheds, shade structures and extra load items, and
    the online Inventory and Loads pages are not store-filtered, so staff see
    unassigned items today.  Excluding them offline would make the phone
    disagree with the screen.  Items that belong to a *different* store are
    excluded.
    """
    if scope.all_stores:
        return Q()
    return Q(**{field: scope.store}) | Q(**{f"{field}__isnull": True})


def _label(value: str | None) -> str:
    # Some Color labels carry a stray leading space (" Burnished Slate").
    return (value or "").strip()


def _iso(value) -> str | None:
    return value.isoformat() if value else None


def _serials(items: Iterable) -> list[str]:
    return sorted(i.serial for i in items if i.serial)


def _option_dicts(shed: Shed) -> list[dict]:
    # Uses the prefetched ``option_links__option``; never queries.
    return [
        {
            "name": link.option.name,
            "quantity": link.quantity,
            "color": _label(link.get_color_display()) if link.color else "",
            "grid_color": (
                _label(link.get_window_grid_color_display())
                if link.window_grid_color
                else ""
            ),
            "note": link.note,
        }
        for link in sorted(shed.option_links.all(), key=lambda link: link.option.name)
    ]


def _is_kit(shed: Shed) -> bool:
    """Mirror ``Shed.is_kit`` using the prefetched options (that property queries)."""
    for link in shed.option_links.all():
        option = link.option
        if (option.name or "").strip().lower() == "kit" or option.code == "SOBOS":
            return True
    return False


def _shed(shed: Shed) -> dict:
    zone = shed.current_lot_zone
    contained_in = shed.contained_in_shed
    return {
        "id": shed.pk,
        "serial": shed.serial,
        "customer_code": shed.customer_code,
        "status": shed.status,
        "width": shed.width,
        "length": shed.length,
        "style": _label(shed.get_style_display()),
        "ned": shed.NED,
        "siding": "Painted" if shed.siding_painted else "Vinyl",
        "lp_smart_siding": shed.lp_smart_siding,
        "siding_color": _label(shed.get_siding_color_display()),
        "trim_color": _label(shed.get_trim_color_display()),
        "window_trim_color": _label(shed.get_window_trim_color_display()),
        "window_grid_color": _label(shed.get_window_grid_color_display()),
        "shutter_color": _label(shed.get_shutter_color_display()),
        "door_color": _label(shed.get_door_color_display()),
        "roofing_color": _label(shed.get_roofing_color_display()),
        "door_location": _label(shed.get_door_location_display()),
        "is_kit": _is_kit(shed),
        "kit_width": shed.kit_width,
        "kit_length": shed.kit_length,
        "pickup_date": _iso(shed.pickup_date),
        "load_id": shed.load_id,
        "deck": shed.planner_assigned_deck or "",
        "contained_in_serial": contained_in.serial if contained_in else None,
        "lot_zone": zone.name if zone else None,
        "lot_position": shed.current_lot_position or "",
        "options": _option_dicts(shed),
    }


def _shade(structure: ShadeStructure) -> dict:
    contained_in = structure.contained_in_shed
    return {
        "id": structure.pk,
        "serial": structure.serial,
        "order_date": _iso(structure.order_date),
        "load_id": structure.load_id,
        "customer_code": structure.customer_code or "",
        "width": structure.width,
        "length": structure.length,
        "style": _label(structure.get_structure_style_display()),
        "shape": _label(structure.get_shape_display()),
        "kit": structure.kit,
        "kit_width": structure.kit_width or "",
        "kit_length": structure.kit_length or "",
        "contained_in_serial": contained_in.serial if contained_in else None,
    }


def _extra(item: ExtraLoadItem) -> dict:
    containers = _serials(item.contained_in_sheds.all())
    return {
        "id": item.pk,
        "name": item.name,
        "category": _label(item.get_category_display()),
        "serial": item.serial,
        "customer_code": item.customer_code,
        "width": item.width,
        "length": item.length,
        "received": item.is_received,
        "contained_in_serials": containers,
        "on_deck": not item.is_received and not containers,
    }


def _part(part: ShedShipmentPart) -> dict:
    containers = _serials(part.contained_in_sheds.all())
    return {
        "id": part.pk,
        "shed_id": part.shed_id,
        "serial": part.serial,
        "part_name": part.part_name,
        "customer_code": part.shed.customer_code,
        "width": part.width,
        "length": part.length,
        "contained_in_serials": containers,
        "on_deck": not containers,
    }


def _shed_queryset(qs):
    return qs.select_related("contained_in_shed", "current_lot_zone").prefetch_related(
        "option_links__option"
    )


def _load_dict(load: TruckLoad, children: dict[str, list]) -> dict:
    return {
        "id": load.pk,
        "state": "received" if load.received_date else "upcoming",
        "received_date": _iso(load.received_date),
        "year": load.year,
        "load_number": load.load_number,
        "label": f"{load.year} Load #{load.load_number}",
        "pickup_date": _iso(load.pickup_date),
        "notes": load.notes or "",
        "sheds": children["sheds"],
        "shade_structures": children["shade_structures"],
        "extra_items": children["extra_items"],
        "shipment_parts": children["shipment_parts"],
    }


def _build_loads(scope: SnapshotScope) -> list[dict]:
    """
    Loads that are scheduled but not received, with everything on them.

    "Scheduled" is the Loads page's default view: pickup date set, not received.
    Loads have no store of their own, so in a store scope a load appears only
    if it carries at least one in-scope item, and only those items are listed.
    """
    # Upcoming: pickup date set, not yet received.  Also received loads that
    # still have sheds sitting in inventory, so "what came on that load" stays
    # answerable while any of it is on the lot.
    inventory_load_ids = set(
        Shed.objects.filter(status=Shed.Status.INVENTORY, load__isnull=False)
        .filter(_store_filter(scope))
        .values_list("load_id", flat=True)
    )
    loads = list(
        TruckLoad.objects.filter(
            Q(pickup_date__isnull=False, received_date__isnull=True)
            | Q(pk__in=inventory_load_ids, received_date__isnull=False)
        ).order_by("pickup_date", "year", "load_number")
    )
    if not loads:
        return []
    load_ids = [load.pk for load in loads]

    sheds = _shed_queryset(
        Shed.objects.filter(load_id__in=load_ids).filter(_store_filter(scope))
    ).order_by("serial")
    shade = ShadeStructure.objects.filter(load_id__in=load_ids).filter(
        _store_filter(scope)
    )
    shade = shade.select_related("contained_in_shed").order_by("serial")
    extras = (
        ExtraLoadItem.objects.filter(load_id__in=load_ids)
        .filter(_store_filter(scope))
        .prefetch_related("contained_in_sheds")
        .order_by("name", "serial")
    )
    parts = (
        ShedShipmentPart.objects.filter(load_id__in=load_ids)
        .filter(_store_filter(scope, "shed__store"))
        .select_related("shed")
        .prefetch_related("contained_in_sheds")
        .order_by("shed__serial", "part_name")
    )

    by_load: dict[int, dict[str, list]] = defaultdict(
        lambda: {
            "sheds": [],
            "shade_structures": [],
            "extra_items": [],
            "shipment_parts": [],
        }
    )
    for shed in sheds:
        by_load[shed.load_id]["sheds"].append(_shed(shed))
    for structure in shade:
        by_load[structure.load_id]["shade_structures"].append(_shade(structure))
    for item in extras:
        by_load[item.load_id]["extra_items"].append(_extra(item))
    for part in parts:
        by_load[part.load_id]["shipment_parts"].append(_part(part))

    result = []
    for load in loads:
        if not scope.all_stores and load.pk not in by_load:
            continue
        children = by_load.get(load.pk) or {
            "sheds": [],
            "shade_structures": [],
            "extra_items": [],
            "shipment_parts": [],
        }
        result.append(_load_dict(load, children))
    return result


def _build_inventory(scope: SnapshotScope) -> list[dict]:
    sheds = _shed_queryset(
        Shed.objects.filter(status=Shed.Status.INVENTORY).filter(_store_filter(scope))
    ).order_by("serial")
    return [_shed(shed) for shed in sheds]


def build_snapshot(user: User) -> dict:
    """Return the full offline snapshot for *user* as plain JSON-able data."""
    scope = resolve_scope(user)
    payload = {
        "schema_version": SCHEMA_VERSION,
        "min_viewer_version": MIN_VIEWER_VERSION,
        "generated_at": timezone.now().isoformat(),
        "scope": scope.as_dict(user),
        "loads": [],
        "inventory": [],
        "wishlist": [],
        "shade_structures": [],
        "extra_items": [],
        "reference": None,
    }
    if scope.is_empty:
        return payload
    payload["loads"] = _build_loads(scope)
    payload["inventory"] = _build_inventory(scope)
    payload["wishlist"] = _build_wishlist(scope)
    payload["shade_structures"] = _build_shade_structures(scope)
    payload["extra_items"] = _build_extra_items(scope)
    # Reference data (lead times, vendors, delivery pricing) is not store data.
    payload["reference"] = build_reference(user)
    return payload


# Wishlist page also hosts the to-order and ordered stages.
_WISHLIST_STATUSES = (
    Shed.Status.WISH_LIST,
    Shed.Status.TO_ORDER,
    Shed.Status.ORDERED,
)


def _build_wishlist(scope: SnapshotScope) -> list[dict]:
    sheds = _shed_queryset(
        Shed.objects.filter(status__in=_WISHLIST_STATUSES).filter(_store_filter(scope))
    ).order_by("status", "serial")
    return [_shed(shed) for shed in sheds]


def _build_shade_structures(scope: SnapshotScope) -> list[dict]:
    structures = (
        ShadeStructure.objects.filter(_store_filter(scope))
        .select_related("contained_in_shed")
        .order_by("-order_date", "-serial")
    )
    return [_shade(structure) for structure in structures]


def _build_extra_items(scope: SnapshotScope) -> list[dict]:
    """Extra load items that are assigned to a load (as the dashboard lists them)."""
    items = (
        ExtraLoadItem.objects.filter(load__isnull=False)
        .filter(_store_filter(scope))
        .select_related("load")
        .prefetch_related("contained_in_sheds")
        .order_by("-load__year", "-load__load_number", "name", "id")
    )
    result = []
    for item in items:
        row = _extra(item)
        row.update(
            {
                "load_id": item.load_id,
                "load_label": f"{item.load.year} Load #{item.load.load_number}",
                "pickup_date": _iso(item.load.pickup_date),
                "delivery_date": _iso(item.load.received_date),
            }
        )
        result.append(row)
    return result

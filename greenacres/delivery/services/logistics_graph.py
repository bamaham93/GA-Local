from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
import re

from delivery.models import LogisticsLane
from delivery.services.logistics_lanes import (
    flow_path,
    item_manufacturers,
    manufacturer_indexes,
)
from delivery.validators import LoadValidator
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone
from inventory.calendar_utils import assign_load_calendar_dates
from inventory.models import (
    ChecklistItemState,
    ChecklistTemplate,
    ChecklistTemplateAssignment,
    ExtraLoadItem,
    Shed,
    ShedShipmentPart,
    ShadeStructure,
    TruckLoad,
)
from leadtime.models import LeadTime, Manufacturer
from lot.models import LotMoveTask
from stores.helpers import get_user_stores
from stores.models import Store


DATE_FORMAT = "%Y-%m-%d"

PIPELINE_STATUSES = (Shed.Status.TO_ORDER, Shed.Status.ORDERED)
INVENTORY_PIPELINE_STATUSES = (Shed.Status.INVENTORY, *PIPELINE_STATUSES)


@dataclass
class GraphBuilder:
    nodes: dict[str, dict] = field(default_factory=dict)
    edges: dict[str, dict] = field(default_factory=dict)
    summary: dict[str, int] = field(
        default_factory=lambda: {
            "stuck": 0,
            "unassigned": 0,
            "scheduled": 0,
            "received": 0,
            "completed": 0,
            "warnings": 0,
            "checklist_total": 0,
            "checklist_completed": 0,
            "checklist_open": 0,
            "critical_path_open": 0,
        }
    )
    burndown: list[dict] = field(default_factory=list)
    critical_path: list[dict] = field(default_factory=list)

    def add_node(
        self,
        node_id: str,
        node_type: str,
        label: str,
        *,
        status: str = "",
        url: str = "",
        severity: str = "normal",
        metadata: dict | None = None,
    ) -> None:
        existing = self.nodes.get(node_id)
        if existing:
            if _severity_rank(severity) > _severity_rank(existing["severity"]):
                existing["severity"] = severity
            existing["metadata"].update(metadata or {})
            return
        self.nodes[node_id] = {
            "id": node_id,
            "type": node_type,
            "label": label,
            "status": status,
            "url": url,
            "severity": severity,
            "metadata": metadata or {},
        }

    def add_edge(
        self,
        source: str,
        target: str,
        edge_type: str,
        *,
        label: str = "",
        severity: str = "normal",
    ) -> None:
        edge_id = f"{edge_type}:{source}:{target}"
        self.edges[edge_id] = {
            "id": edge_id,
            "source": source,
            "target": target,
            "type": edge_type,
            "label": label,
            "severity": severity,
        }

    def add_warning(self, target_id: str, message: str, *, severity: str = "warning") -> None:
        warning_id = f"warning:{target_id}:{len(self.edges)}"
        self.add_node(
            warning_id,
            "warning",
            message,
            status=severity,
            severity=severity,
            metadata={"message": message},
        )
        self.add_edge(warning_id, target_id, "warning", label="warning", severity=severity)
        self.summary["warnings"] += 1
        if severity == "danger":
            self.summary["stuck"] += 1

    def as_payload(self) -> dict:
        return {
            "nodes": list(self.nodes.values()),
            "edges": list(self.edges.values()),
            "summary": self.summary,
            "burndown": self.burndown,
            "critical_path": self.critical_path,
        }


def build_logistics_graph(user, params) -> dict:
    filters = _parse_filters(params)
    allowed_store_ids = _allowed_store_ids(user)
    builder = GraphBuilder()

    stores = list(_store_queryset(allowed_store_ids).select_related("default_logistics_hub"))
    for store in stores:
        if _filter_store(store.id, filters):
            builder.add_node(
                f"store:{store.id}",
                "store",
                store.name,
                status="active" if store.active else "inactive",
                metadata={"store_id": store.id, "store_code": store.code},
            )

    sheds = list(
        _filter_sheds(
            Shed.objects.select_related(
                "load",
                "load__current_lane",
                "store",
                "store__default_logistics_hub",
                "current_lot_zone",
                "manufacturer",
            ),
            allowed_store_ids,
            filters,
        )
    )
    structures = list(
        _filter_structures(
            ShadeStructure.objects.select_related(
                "load",
                "load__current_lane",
                "store",
                "store__default_logistics_hub",
                "manufacturer",
            ),
            allowed_store_ids,
            filters,
        )
    )
    extra_items = list(
        _filter_extra_items(
            ExtraLoadItem.objects.select_related(
                "load",
                "load__current_lane",
                "store",
                "store__default_logistics_hub",
                "manufacturer",
            ).prefetch_related("po_line_items"),
            allowed_store_ids,
            filters,
        )
    )
    shed_parts = list(
        _filter_shed_parts(
            ShedShipmentPart.objects.select_related(
                "load",
                "load__current_lane",
                "shed",
                "shed__store",
                "shed__store__default_logistics_hub",
                "shed__manufacturer",
            ),
            allowed_store_ids,
            filters,
        )
    )

    visible_load_ids = {
        item.load_id
        for item in [*sheds, *structures, *extra_items, *shed_parts]
        if item.load_id
    }
    loads = list(
        _filter_loads(
            TruckLoad.objects.select_related("current_lane"),
            visible_load_ids,
            allowed_store_ids,
            filters,
        )
    )
    visible_load_ids.update(load.id for load in loads)
    calendar_dates_by_load_id = assign_load_calendar_dates(loads)
    checklist_by_key = _checklist_snapshots(sheds, structures, extra_items)

    for load in loads:
        _add_load(builder, load, calendar_dates_by_load_id.get(load.id))

    for shed in sheds:
        _add_shed(builder, shed, checklist_by_key.get(("shed", shed.id), _empty_checklist()))
    for structure in structures:
        _add_structure(
            builder,
            structure,
            checklist_by_key.get(("shade_structure", structure.id), _empty_checklist()),
        )
    for item in extra_items:
        _add_extra_item(
            builder,
            item,
            checklist_by_key.get(("extra_load_item", item.id), _empty_checklist()),
        )
    for part in shed_parts:
        _add_shed_part(builder, part)

    _add_burndown_and_critical_path(
        builder,
        loads,
        sheds,
        structures,
        extra_items,
        shed_parts,
        checklist_by_key,
        calendar_dates_by_load_id,
    )

    visible_shed_ids = {shed.id for shed in sheds}
    _add_lot_move_tasks(builder, visible_shed_ids)
    _add_load_warnings(builder, loads)

    flow_map = _build_flow_map(
        builder,
        stores,
        sheds,
        structures,
        extra_items,
        shed_parts,
        loads,
    )
    payload = _warnings_only_payload(builder) if filters["warnings_only"] else builder.as_payload()
    payload["flow_map"] = flow_map
    return payload


FLOW_STAGE_LABELS = {
    "wish_list": "Wish list review",
    "ready_to_order": "Ready to order",
    "at_vendor": "At vendor",
    "scheduled": "Pickup scheduled",
    "in_transit": "In transit",
    "at_facility": "At CrossCut facility",
    "completed": "Completed",
}


def _build_flow_map(
    builder: GraphBuilder,
    stores: list[Store],
    sheds: list[Shed],
    structures: list[ShadeStructure],
    extra_items: list[ExtraLoadItem],
    shed_parts: list[ShedShipmentPart],
    loads: list[TruckLoad],
) -> dict:
    manufacturers, manufacturer_by_code, manufacturer_by_name = manufacturer_indexes()
    lead_times_by_manufacturer = defaultdict(list)
    for lead_time in LeadTime.objects.select_related("manufacturer"):
        lead_times_by_manufacturer[lead_time.manufacturer_id].append(lead_time)
    store_by_id = {store.id: store for store in stores}
    routes: dict[tuple[str, str], dict] = {}
    orders = []
    visible_manufacturer_ids = set()
    stage_counts = {stage: 0 for stage in FLOW_STAGE_LABELS}

    item_rows = [
        *[("shed", shed, shed.serial or f"Shed {shed.id}", shed.store) for shed in sheds],
        *[
            (
                "shade_structure",
                structure,
                structure.serial or f"Shade {structure.id}",
                structure.store,
            )
            for structure in structures
        ],
        *[
            (
                "extra_load_item",
                item,
                item.serial or item.name,
                item.store,
            )
            for item in extra_items
        ],
        *[
            (
                "shed_shipment_part",
                part,
                part.serial or f"{part.shed.serial} {part.part_name}".strip(),
                part.shed.store,
            )
            for part in shed_parts
        ],
    ]

    for item_type, item, label, store in item_rows:
        manufacturers_for_item = item_manufacturers(
            item_type,
            item,
            manufacturer_by_code,
            manufacturer_by_name,
        )
        visible_manufacturer_ids.update(
            manufacturer.id for manufacturer in manufacturers_for_item
        )
        stage = _flow_stage(item_type, item)
        stage_counts[stage] += 1
        node = builder.nodes.get(f"{item_type}:{item.id}", {})
        route_paths = []
        for manufacturer in manufacturers_for_item:
            path = flow_path(manufacturer, store)
            route_paths.append(path)
            for source, target in zip(path, path[1:]):
                _add_flow_segment(routes, source, target, stage, item_type, item.id)
        orders.append(
            _flow_order(
                item_type,
                item,
                label,
                store,
                manufacturers_for_item,
                route_paths,
                stage,
                node,
                store_by_id,
                lead_times_by_manufacturer,
            )
        )

    locations = [
        _manufacturer_location(manufacturer)
        for manufacturer in manufacturers
        if manufacturer.active or manufacturer.id in visible_manufacturer_ids
    ] + [_store_location(store) for store in stores]

    location_ids = {location["id"] for location in locations}
    lane_models = list(
        LogisticsLane.objects.filter(
            Q(active=True) | Q(current_loads__id__in=[load.id for load in loads])
        )
        .distinct()
        .order_by("sequence", "label", "id")
        .prefetch_related("stops")
    )
    lane_models = [
        lane
        for lane in lane_models
        if all(location_key in location_ids for location_key in lane.location_keys)
    ]
    lane_by_id = {lane.id: lane for lane in lane_models}
    orders_by_load_id: dict[int, list[dict]] = {}
    for order in orders:
        if order["load_id"]:
            orders_by_load_id.setdefault(order["load_id"], []).append(order)

    lane_groups: dict[int, dict] = {}
    for load in loads:
        lane = lane_by_id.get(load.current_lane_id)
        if not lane:
            continue
        group = lane_groups.setdefault(
            lane.id,
            {
                "lane_id": lane.id,
                "lane_label": lane.label,
                "load_count": 0,
                "order_count": 0,
                "loads": [],
                "order_ids": [],
            },
        )
        load_orders = orders_by_load_id.get(load.id, [])
        group["load_count"] += 1
        group["order_count"] += len(load_orders)
        group["order_ids"].extend(order["id"] for order in load_orders)
        group["loads"].append(
            {
                "id": load.id,
                "label": f"{load.year} Load #{load.load_number}",
                "url": reverse("review_load", args=[load.id]),
                "lane_updated_at": (
                    load.lane_updated_at.isoformat() if load.lane_updated_at else ""
                ),
            }
        )

    lanes = [
        {
            "id": lane.id,
            "label": lane.label,
            "source": lane.start_location_key,
            "target": lane.end_location_key,
            "location_keys": lane.location_keys,
            "sequence": lane.sequence,
            "active": lane.active,
        }
        for lane in lane_models
    ]
    _attach_vendor_work(locations, orders)
    bubbles = _flow_bubbles(orders, loads, lane_by_id)

    return {
        "locations": locations,
        "routes": list(routes.values()),
        "lanes": lanes,
        "lane_groups": list(lane_groups.values()),
        "bubbles": bubbles,
        "orders": sorted(
            orders,
            key=lambda row: (
                _flow_stage_sort(row["stage"]),
                row["pickup_date"] or "9999-12-31",
                row["label"],
            ),
        ),
        "summary": {
            "total": len(orders),
            "awaiting_order": stage_counts["wish_list"] + stage_counts["ready_to_order"],
            "at_vendor": stage_counts["at_vendor"],
            "scheduled": stage_counts["scheduled"],
            "in_transit": stage_counts["in_transit"],
            "at_facility": stage_counts["at_facility"],
            "completed": stage_counts["completed"],
            "attention": sum(
                1 for order in orders if order["severity"] in {"warning", "danger"}
            ),
        },
        "unmapped_locations": [
            {"id": location["id"], "label": location["label"], "type": location["type"]}
            for location in locations
            if location["latitude"] is None or location["longitude"] is None
        ],
    }


def _manufacturer_location(manufacturer: Manufacturer) -> dict:
    return {
        "id": f"manufacturer:{manufacturer.id}",
        "type": "vendor",
        "label": manufacturer.name,
        "code": manufacturer.code,
        "location": manufacturer.logistics_location,
        "latitude": _coordinate(manufacturer.latitude),
        "longitude": _coordinate(manufacturer.longitude),
        "is_hub": False,
    }


def _store_location(store: Store) -> dict:
    return {
        "id": f"store:{store.id}",
        "type": "hub" if store.is_logistics_hub else "facility",
        "label": store.name,
        "code": store.code,
        "location": store.logistics_location,
        "latitude": _coordinate(store.latitude),
        "longitude": _coordinate(store.longitude),
        "is_hub": store.is_logistics_hub,
    }


def _coordinate(value) -> float | None:
    return float(value) if value is not None else None


def _flow_stage(item_type: str, item) -> str:
    if item_type == "shed_shipment_part":
        status = item.shed.status
    else:
        status = getattr(item, "status", "")
    load = getattr(item, "load", None)
    if status == Shed.Status.SOLD:
        return "completed"
    if status == Shed.Status.INVENTORY or (load and load.received_date):
        return "at_facility"
    if load and load.current_lane_id:
        return "in_transit"
    if load and load.pickup_date and load.pickup_date <= timezone.localdate():
        return "in_transit"
    if load and load.pickup_date:
        return "scheduled"
    if status == Shed.Status.WISH_LIST:
        return "wish_list"
    if status == Shed.Status.TO_ORDER:
        return "ready_to_order"
    return "at_vendor"


def _add_flow_segment(routes, source, target, stage, item_type, item_id):
    key = (source, target)
    route = routes.setdefault(
        key,
        {
            "id": f"route:{source}:{target}",
            "source": source,
            "target": target,
            "count": 0,
            "stage_counts": {stage_key: 0 for stage_key in FLOW_STAGE_LABELS},
            "order_ids": [],
        },
    )
    route["count"] += 1
    route["stage_counts"][stage] += 1
    route["order_ids"].append(f"{item_type}:{item_id}")


def _flow_order(
    item_type,
    item,
    label,
    store,
    manufacturers,
    route_paths,
    stage,
    node,
    store_by_id,
    lead_times_by_manufacturer,
):
    load = getattr(item, "load", None)
    if item_type == "shed_shipment_part":
        customer_code = item.shed.customer_code or ""
    else:
        customer_code = getattr(item, "customer_code", "") or ""
    route_labels = []
    locations_by_id = {
        **{f"manufacturer:{manufacturer.id}": manufacturer.name for manufacturer in manufacturers},
        **{f"store:{store_id}": value.name for store_id, value in store_by_id.items()},
    }
    for path in route_paths:
        route_labels.append(" → ".join(locations_by_id.get(location_id, location_id) for location_id in path))
    last_known, next_step = _flow_explanation(stage, manufacturers, store, load)
    checklist = node.get("metadata", {}).get("checklist", {})
    return {
        "id": f"{item_type}:{item.id}",
        "type": item_type,
        "type_label": _item_type_label(item_type, item),
        "bubble_type": _item_bubble_type(item_type, item),
        "label": label,
        "customer_code": customer_code,
        "stage": stage,
        "stage_label": f"At {store.name}" if stage == "at_facility" and store else FLOW_STAGE_LABELS[stage],
        "last_known": last_known,
        "next_step": next_step,
        "manufacturer_labels": [manufacturer.name for manufacturer in manufacturers],
        "store_label": store.name if store else "",
        "store_location_id": f"store:{store.id}" if store else "",
        "route_labels": route_labels,
        "route_paths": route_paths,
        "load_id": load.id if load else None,
        "load_label": f"{load.year} Load #{load.load_number}" if load else "",
        "current_lane_id": load.current_lane_id if load else None,
        "current_lane_label": (
            load.current_lane.label if load and load.current_lane_id else ""
        ),
        "lane_updated_at": (
            load.lane_updated_at.isoformat()
            if load and load.lane_updated_at
            else ""
        ),
        "pickup_date": _iso(load.pickup_date) if load else "",
        "received_date": _iso(load.received_date) if load else "",
        "severity": node.get("severity", "normal"),
        "checklist_open": checklist.get("open", 0),
        "url": node.get("url", ""),
        "vendor_work": _vendor_work_entries(
            item_type,
            item,
            manufacturers,
            load,
            lead_times_by_manufacturer,
        ),
    }


def _item_type_label(item_type, item) -> str:
    if item_type == "shed":
        return "Shed"
    if item_type == "extra_load_item":
        if item.category == ExtraLoadItem.Category.FURNITURE:
            return "Furniture PO"
        return "Cargo PO"
    if item_type == "shade_structure":
        return "Shade structure"
    return "Shed part"


def _item_bubble_type(item_type, item) -> str:
    if item_type == "shed":
        return "shed"
    if item_type == "extra_load_item":
        if item.category == ExtraLoadItem.Category.FURNITURE:
            return "furniture"
        return "cargo"
    if item_type == "shade_structure":
        return "structure"
    return "shed_part"


def _vendor_work_entries(
    item_type,
    item,
    manufacturers,
    load,
    lead_times_by_manufacturer,
) -> list[dict]:
    return [
        {
            "vendor_location_id": f"manufacturer:{manufacturer.id}",
            **_vendor_work_timing(
                item_type,
                item,
                manufacturer,
                load,
                lead_times_by_manufacturer.get(manufacturer.id, []),
            ),
        }
        for manufacturer in manufacturers
    ]


def _vendor_work_timing(item_type, item, manufacturer, load, lead_times) -> dict:
    po_lines = []
    if item_type == "extra_load_item":
        vendor_names = {
            manufacturer.code.strip().casefold(),
            manufacturer.name.strip().casefold(),
        }
        po_lines = [
            line
            for line in item.po_line_items.all()
            if line.vendor.strip().casefold() in vendor_names
        ]

    order_dates = [line.order_date for line in po_lines if line.order_date]
    order_date = min(order_dates) if order_dates else _item_order_date(item_type, item, load)
    eta_dates = [line.eta_date for line in po_lines if line.eta_date]
    expected_date = max(eta_dates) if eta_dates else None
    estimate_source = "PO ETA" if expected_date else ""

    if not expected_date and order_date and len(lead_times) == 1:
        lead_time = lead_times[0]
        lead_time_days = _lead_time_days(lead_time)
        if lead_time_days is not None:
            expected_date = order_date + timedelta(days=lead_time_days)
            estimate_source = (
                f"{lead_time.lead_time} "
                f"{LeadTime.time_unit_choices[lead_time.leadtime_units].lower()} lead time"
            )

    percent_elapsed = None
    if order_date and expected_date and expected_date > order_date:
        percent_elapsed = min(
            100,
            max(
                0,
                round(
                    100
                    * (timezone.localdate() - order_date).days
                    / (expected_date - order_date).days
                ),
            ),
        )

    return {
        "order_date": _iso(order_date),
        "expected_date": _iso(expected_date),
        "estimate_source": estimate_source,
        "percent_elapsed": percent_elapsed,
        "past_due": bool(expected_date and timezone.localdate() > expected_date),
    }


def _item_order_date(item_type, item, load) -> date | None:
    if item_type == "shed_shipment_part":
        order_date = item.shed.order_date
    else:
        order_date = getattr(item, "order_date", None)
    return order_date or (load.order_date if load else None)


def _lead_time_days(lead_time: LeadTime) -> int | None:
    match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*", lead_time.lead_time or "")
    if not match:
        return None
    unit_days = {"days": 1, "wks": 7, "months": 30}.get(lead_time.leadtime_units)
    if not unit_days:
        return None
    return round(float(match.group(1)) * unit_days)


def _attach_vendor_work(locations: list[dict], orders: list[dict]) -> None:
    location_by_id = {location["id"]: location for location in locations}
    for order in orders:
        if order["stage"] not in {"at_vendor", "scheduled"}:
            continue
        for timing in order["vendor_work"]:
            location = location_by_id.get(timing["vendor_location_id"])
            if not location or location["type"] != "vendor":
                continue
            location.setdefault("vendor_work", []).append(
                {
                    "id": order["id"],
                    "label": order["label"],
                    "type_label": order["type_label"],
                    "stage_label": order["stage_label"],
                    "url": order["url"],
                    **timing,
                }
            )


def _flow_bubbles(orders: list[dict], loads: list[TruckLoad], lane_by_id: dict) -> list[dict]:
    bubbles = []
    orders_by_load_id = defaultdict(list)
    for order in orders:
        if order["load_id"]:
            orders_by_load_id[order["load_id"]].append(order)
        elif order["stage"] == "at_facility":
            position = _order_route_endpoint(order)
            if position:
                bubbles.append(
                    {
                        "id": f"item:{order['id']}",
                        "kind": "item",
                        "bubble_type": order["bubble_type"],
                        "label": order["label"],
                        "type_label": order["type_label"],
                        "stage_label": order["stage_label"],
                        "position": position,
                        "contents": [_bubble_content(order)],
                    }
                )

    for load in loads:
        load_orders = orders_by_load_id.get(load.id, [])
        if not load_orders:
            continue
        lane = lane_by_id.get(load.current_lane_id)
        for position, positioned_orders in _load_bubble_positions(load, load_orders, lane):
            bubbles.append(
                {
                    "id": f"load:{load.id}:{position['key']}",
                    "kind": "load",
                    "bubble_type": "load",
                    "label": f"Load #{load.load_number}",
                    "type_label": f"{load.year} Load #{load.load_number}",
                    "stage_label": _load_stage_label(load),
                    "position": position,
                    "contents": [_bubble_content(order) for order in positioned_orders],
                    "load_contents": [_bubble_content(order) for order in load_orders],
                }
            )
    return bubbles


def _load_bubble_positions(load, orders: list[dict], lane) -> list[tuple[dict, list[dict]]]:
    if lane:
        route = getattr(
            lane,
            "location_keys",
            [lane.start_location_key, lane.end_location_key],
        )
        return [
            (
                {"kind": "route", "key": f"lane:{lane.id}", "route_path": route},
                orders,
            )
        ]

    if load.received_date:
        return _group_load_orders(orders, _order_route_endpoint)
    if load.pickup_date and load.pickup_date <= timezone.localdate():
        return _group_load_orders(orders, _order_route_path)
    return _group_load_orders(orders, _order_route_start)


def _group_load_orders(orders: list[dict], position_getter) -> list[tuple[dict, list[dict]]]:
    groups = {}
    for order in orders:
        position = position_getter(order)
        if position:
            key = _position_key(position)
            groups.setdefault(key, (position, []))[1].append(order)
    return list(groups.values())


def _order_route_start(order: dict) -> dict | None:
    if not order["route_paths"] or not order["route_paths"][0]:
        return None
    location_id = order["route_paths"][0][0]
    return {"kind": "location", "key": location_id, "location_id": location_id}


def _order_route_endpoint(order: dict) -> dict | None:
    if order["route_paths"] and order["route_paths"][0]:
        location_id = order["route_paths"][0][-1]
    else:
        location_id = order.get("store_location_id")
    if not location_id:
        return None
    return {"kind": "location", "key": location_id, "location_id": location_id}


def _order_route_path(order: dict) -> dict | None:
    if not order["route_paths"] or len(order["route_paths"][0]) < 2:
        return None
    route_path = order["route_paths"][0]
    return {
        "kind": "route",
        "key": "route:" + ":".join(route_path),
        "route_path": route_path,
    }


def _position_key(position: dict) -> str:
    return position["key"]


def _bubble_content(order: dict) -> dict:
    return {
        "id": order["id"],
        "label": order["label"],
        "type_label": order["type_label"],
        "stage_label": order["stage_label"],
        "url": order["url"],
    }


def _load_stage_label(load) -> str:
    if load.received_date:
        return "Received at CrossCut"
    if load.current_lane_id:
        return "Confirmed in transit"
    if load.pickup_date and load.pickup_date <= timezone.localdate():
        return "In transit"
    if load.pickup_date:
        return "Pickup scheduled"
    return "Planned load"


def _flow_explanation(stage, manufacturers, store, load):
    vendor_label = ", ".join(manufacturer.name for manufacturer in manufacturers) or "Vendor not assigned"
    store_label = store.name if store else "receiving facility not assigned"
    load_label = f"{load.year} Load #{load.load_number}" if load else ""
    if load and load.current_lane_id and not load.received_date:
        return (
            f"On {load.current_lane.label}",
            "Confirm the next logistics lane or receive the load",
        )
    if stage == "wish_list":
        return "CrossCut wish list", "Complete review and move the order to To Order"
    if stage == "ready_to_order":
        return "CrossCut order queue", f"Submit the order to {vendor_label}"
    if stage == "at_vendor":
        next_step = f"Assign a load and pickup date for {store_label}"
        if load:
            next_step = f"Schedule pickup for {load_label}"
        return vendor_label, next_step
    if stage == "scheduled":
        return vendor_label, f"Pickup on {_iso(load.pickup_date)} via {load_label}"
    if stage == "in_transit":
        return f"In transit from {vendor_label} toward {store_label}", f"Receive {load_label} at {store_label}"
    if stage == "at_facility":
        return store_label, "Available for CrossCut fulfillment or a warehouse transfer"
    return store_label, "Fulfillment completed in CrossCut"


def _flow_stage_sort(stage: str) -> int:
    return {
        "in_transit": 0,
        "scheduled": 1,
        "at_vendor": 2,
        "ready_to_order": 3,
        "wish_list": 4,
        "at_facility": 5,
        "completed": 6,
    }.get(stage, 99)


def available_logistics_stores(user):
    allowed_store_ids = _allowed_store_ids(user)
    return _store_queryset(allowed_store_ids)


def _add_load(builder: GraphBuilder, load: TruckLoad, estimated_delivery_date: date | None) -> None:
    severity = "danger" if not load.pickup_date else "normal"
    if load.received_date:
        status = "received"
        builder.summary["received"] += 1
    elif load.pickup_date:
        status = "scheduled"
        builder.summary["scheduled"] += 1
    else:
        status = "missing_pickup"

    node_id = f"load:{load.id}"
    builder.add_node(
        node_id,
        "truck_load",
        f"{load.year} Load #{load.load_number}",
        status=status,
        url=reverse("review_load", args=[load.id]),
        severity=severity,
        metadata={
            "load_id": load.id,
            "load_number": load.load_number,
            "year": load.year,
            "pickup_date": _iso(load.pickup_date),
            "received_date": _iso(load.received_date),
            "estimated_delivery_date": _iso(estimated_delivery_date),
            "checklist_open": 0,
            "critical_path_open": 0,
        },
    )
    if load.pickup_date:
        _add_date_node(builder, load.pickup_date, "Ship")
        builder.add_edge(node_id, f"date:{_iso(load.pickup_date)}", "scheduled_for_pickup", label="ship")
    if load.received_date:
        _add_date_node(builder, load.received_date, "Received")
        builder.add_edge(node_id, f"date:{_iso(load.received_date)}", "received_on_load", label="received")


def _add_shed(builder: GraphBuilder, shed: Shed, checklist: dict) -> None:
    node_id = f"shed:{shed.id}"
    severity = _item_severity(shed.load_id, shed.status)
    builder.add_node(
        node_id,
        "shed",
        shed.serial or f"Shed {shed.id}",
        status=shed.status,
        url=reverse("edit_shed", args=[shed.id]),
        severity=severity,
        metadata={
            "serial": shed.serial,
            "customer_code": shed.customer_code or "",
            "status_display": shed.get_status_display(),
            "size": f"{shed.width}x{shed.length}",
            "store_id": shed.store_id,
            "load_id": shed.load_id,
            "pickup_date": _iso(shed.pickup_date),
            "ship_date": _iso(shed.load.pickup_date) if shed.load_id else _iso(shed.pickup_date),
            "lot_zone": str(shed.current_lot_zone) if shed.current_lot_zone_id else "",
            "checklist": checklist,
        },
    )
    _connect_common_item(builder, node_id, shed, shed.customer_code)
    if shed.current_lot_zone_id:
        zone_id = f"lot_zone:{shed.current_lot_zone_id}"
        builder.add_node(zone_id, "lot_zone", str(shed.current_lot_zone), metadata={"lot_zone_id": shed.current_lot_zone_id})
        builder.add_edge(node_id, zone_id, "in_lot_zone", label="located in")
    if shed.status == Shed.Status.SOLD:
        builder.summary["completed"] += 1


def _add_structure(builder: GraphBuilder, structure: ShadeStructure, checklist: dict) -> None:
    node_id = f"shade_structure:{structure.id}"
    severity = "warning" if not structure.load_id else "normal"
    builder.add_node(
        node_id,
        "shade_structure",
        structure.serial or f"Shade {structure.id}",
        status=structure.get_structure_style_display(),
        url=reverse("edit_shade_structure", args=[structure.id]),
        severity=severity,
        metadata={
            "serial": structure.serial,
            "customer_code": structure.customer_code or "",
            "size": f"{structure.width}x{structure.length}",
            "store_id": structure.store_id,
            "load_id": structure.load_id,
            "order_date": _iso(structure.order_date),
            "ship_date": _iso(structure.load.pickup_date) if structure.load_id else "",
            "checklist": checklist,
        },
    )
    _connect_common_item(builder, node_id, structure, structure.customer_code)


def _add_extra_item(builder: GraphBuilder, item: ExtraLoadItem, checklist: dict) -> None:
    node_id = f"extra_load_item:{item.id}"
    severity = "warning" if not item.load_id else "normal"
    builder.add_node(
        node_id,
        "extra_load_item",
        item.serial or item.name,
        status=item.category,
        severity=severity,
        metadata={
            "serial": item.serial,
            "name": item.name,
            "category": item.category,
            "store_id": item.store_id,
            "load_id": item.load_id,
            "size": f"{item.width}x{item.length}" if item.width or item.length else "",
            "ship_date": _iso(item.load.pickup_date) if item.load_id else "",
            "checklist": checklist,
        },
    )
    _connect_common_item(builder, node_id, item, "")


def _add_shed_part(builder: GraphBuilder, part: ShedShipmentPart) -> None:
    node_id = f"shed_shipment_part:{part.id}"
    severity = "warning" if not part.load_id else "normal"
    shed_node_id = f"shed:{part.shed_id}"
    if shed_node_id not in builder.nodes:
        builder.add_node(
            shed_node_id,
            "shed",
            part.shed.serial or f"Shed {part.shed_id}",
            status=part.shed.status,
            url=reverse("edit_shed", args=[part.shed_id]),
            metadata={
                "serial": part.shed.serial,
                "customer_code": part.shed.customer_code or "",
                "store_id": part.shed.store_id,
                "load_id": part.shed.load_id,
            },
        )
    builder.add_node(
        node_id,
        "shed_shipment_part",
        part.serial,
        status="shipment_part",
        severity=severity,
        metadata={
            "shed_id": part.shed_id,
            "part_name": part.part_name,
            "load_id": part.load_id,
            "store_id": part.shed.store_id,
            "size": f"{part.width}x{part.length}",
        },
    )
    builder.add_edge(node_id, shed_node_id, "part_of", label="part of")
    _connect_common_item(builder, node_id, part, part.shed.customer_code)


def _connect_common_item(builder: GraphBuilder, node_id: str, item, customer_code: str | None) -> None:
    if item.load_id:
        builder.add_edge(node_id, f"load:{item.load_id}", "assigned_to_load", label="load")
    elif not _ignore_missing_load(item):
        builder.summary["unassigned"] += 1
        builder.add_warning(node_id, "Unassigned to a load", severity="warning")
    store_id = getattr(item, "store_id", None)
    if store_id:
        builder.add_edge(node_id, f"store:{store_id}", "located_at_store", label="store")
    if customer_code:
        customer_id = f"customer:{customer_code}"
        builder.add_node(customer_id, "customer", customer_code, metadata={"customer_code": customer_code})
        builder.add_edge(node_id, customer_id, "pending_customer_delivery", label="customer")


def _add_lot_move_tasks(builder: GraphBuilder, visible_shed_ids: set[int]) -> None:
    if not visible_shed_ids:
        return
    tasks = LotMoveTask.objects.filter(shed_id__in=visible_shed_ids).select_related("from_zone", "to_zone", "shed")
    tasks = tasks.filter(Q(status__in=LotMoveTask.ACTIVE_STATUSES) | Q(status=LotMoveTask.Status.BLOCKED))
    for task in tasks:
        task_id = f"lot_move:{task.id}"
        severity = "danger" if task.status == LotMoveTask.Status.BLOCKED else "warning"
        builder.add_node(
            task_id,
            "lot_move",
            f"Move {task.shed.serial}",
            status=task.status,
            severity=severity,
            metadata={
                "shed_id": task.shed_id,
                "from_zone": str(task.from_zone),
                "to_zone": str(task.to_zone),
                "priority": task.priority,
            },
        )
        builder.add_edge(task_id, f"shed:{task.shed_id}", "lot_move_task", label=task.get_status_display(), severity=severity)
        if task.status == LotMoveTask.Status.BLOCKED:
            builder.add_warning(f"shed:{task.shed_id}", f"Blocked lot move: {task.reason or task.notes or task.to_zone}", severity="danger")


def _add_load_warnings(builder: GraphBuilder, loads: list[TruckLoad]) -> None:
    validator = LoadValidator()
    for load in loads:
        load_id = f"load:{load.id}"
        if not load.pickup_date:
            builder.add_warning(load_id, "Missing pickup date", severity="danger")
        results = validator.validate_load(load)
        for result in results:
            severity = "warning" if result.severity == "warning" else "danger"
            builder.add_warning(load_id, result.message, severity=severity)


def _add_burndown_and_critical_path(
    builder: GraphBuilder,
    loads: list[TruckLoad],
    sheds: list[Shed],
    structures: list[ShadeStructure],
    extra_items: list[ExtraLoadItem],
    shed_parts: list[ShedShipmentPart],
    checklist_by_key: dict[tuple[str, int], dict],
    calendar_dates_by_load_id: dict[int, date],
) -> None:
    load_rows: dict[int, dict] = {
        load.id: {
            "load_id": load.id,
            "load_label": f"{load.year} Load #{load.load_number}",
            "ship_date": _iso(load.pickup_date),
            "estimated_delivery_date": _iso(load.received_date or calendar_dates_by_load_id.get(load.id)),
            "total": 0,
            "completed": 0,
            "open": 0,
            "percent_complete": 0,
        }
        for load in loads
    }
    critical_rows = []

    def add_item(target_type: str, item, label: str, load_id: int | None, status: str = "") -> None:
        checklist = checklist_by_key.get((target_type, item.id), _empty_checklist())
        builder.summary["checklist_total"] += checklist["total"]
        builder.summary["checklist_completed"] += checklist["completed"]
        builder.summary["checklist_open"] += checklist["open"]

        if load_id and load_id in load_rows:
            row = load_rows[load_id]
            row["total"] += checklist["total"]
            row["completed"] += checklist["completed"]
            row["open"] += checklist["open"]

        item_ship_date = _item_ship_date(item)
        if checklist["open"] or _critical_status_reason(target_type, item, status):
            reason = _critical_status_reason(target_type, item, status) or f"{checklist['open']} checklist item(s) open"
            severity = _critical_severity(item_ship_date, checklist["open"], reason)
            critical_rows.append(
                {
                    "id": f"{target_type}:{item.id}",
                    "type": target_type,
                    "label": label,
                    "load_id": load_id,
                    "load_label": load_rows.get(load_id, {}).get("load_label", ""),
                    "ship_date": _iso(item_ship_date),
                    "status": status,
                    "reason": reason,
                    "checklist_total": checklist["total"],
                    "checklist_completed": checklist["completed"],
                    "checklist_open": checklist["open"],
                    "percent_complete": checklist["percent_complete"],
                    "severity": severity,
                    "url": _item_url(target_type, item),
                }
            )

    for shed in sheds:
        add_item("shed", shed, shed.serial or f"Shed {shed.id}", shed.load_id, shed.status)
    for structure in structures:
        add_item(
            "shade_structure",
            structure,
            structure.serial or f"Shade {structure.id}",
            structure.load_id,
            structure.get_structure_style_display(),
        )
    for item in extra_items:
        add_item("extra_load_item", item, item.serial or item.name, item.load_id, item.category)
    for part in shed_parts:
        part_snapshot = _empty_checklist()
        if part.load_id and part.load_id in load_rows:
            # Shipment parts inherit the parent shed's checklist pressure for the first pass.
            parent_snapshot = checklist_by_key.get(("shed", part.shed_id), part_snapshot)
            load_rows[part.load_id]["total"] += parent_snapshot["total"]
            load_rows[part.load_id]["completed"] += parent_snapshot["completed"]
            load_rows[part.load_id]["open"] += parent_snapshot["open"]

    for row in load_rows.values():
        row["percent_complete"] = _percent(row["completed"], row["total"])
        if row["open"]:
            load_node = builder.nodes.get(f"load:{row['load_id']}")
            if load_node:
                load_node["metadata"]["checklist_open"] = row["open"]
        builder.burndown.append(row)

    critical_rows.sort(key=lambda row: (_critical_sort(row), row["ship_date"] or "9999-12-31", row["label"]))
    builder.critical_path = critical_rows
    builder.summary["critical_path_open"] = len(critical_rows)
    for row in critical_rows:
        if row["load_id"]:
            load_node = builder.nodes.get(f"load:{row['load_id']}")
            if load_node:
                load_node["metadata"]["critical_path_open"] += 1


def _checklist_snapshots(
    sheds: list[Shed],
    structures: list[ShadeStructure],
    extra_items: list[ExtraLoadItem],
) -> dict[tuple[str, int], dict]:
    targets = [
        ("shed", Shed, sheds, lambda shed: (shed.style, shed.checklist_type)),
        (
            "shade_structure",
            ShadeStructure,
            structures,
            lambda structure: (structure.structure_style, structure.checklist_type),
        ),
        (
            "extra_load_item",
            ExtraLoadItem,
            extra_items,
            lambda item: (item.category, item.checklist_type),
        ),
    ]
    snapshots: dict[tuple[str, int], dict] = {}
    for target_type, model, objects, category_for in targets:
        if not objects:
            continue
        content_type = ContentType.objects.get_for_model(model)
        object_ids = [obj.id for obj in objects]
        assignments_by_object: dict[int, list[ChecklistTemplate]] = {}
        assigned_templates = (
            ChecklistTemplateAssignment.objects.filter(
                content_type=content_type,
                object_id__in=object_ids,
                template__is_active=True,
            )
            .select_related("template")
            .prefetch_related("template__items")
        )
        for assignment in assigned_templates:
            assignments_by_object.setdefault(assignment.object_id, []).append(assignment.template)

        fallback_templates = _fallback_templates(target_type, objects, category_for)
        template_item_ids = {
            item.id
            for templates in [*assignments_by_object.values(), *fallback_templates.values()]
            for template in templates
            for item in template.items.all()
        }
        completed_state_ids = set()
        if template_item_ids:
            completed_state_ids = set(
                ChecklistItemState.objects.filter(
                    content_type=content_type,
                    object_id__in=object_ids,
                    template_item_id__in=template_item_ids,
                    is_completed=True,
                ).values_list("object_id", "template_item_id")
            )

        for obj in objects:
            templates = assignments_by_object.get(obj.id) or fallback_templates.get(obj.id, [])
            template_items = [
                item for template in templates for item in template.items.all()
            ]
            total = len(template_items)
            completed = sum(
                1 for item in template_items if (obj.id, item.id) in completed_state_ids
            )
            snapshots[(target_type, obj.id)] = {
                "total": total,
                "completed": completed,
                "open": max(total - completed, 0),
                "percent_complete": _percent(completed, total),
                "template_names": [template.name for template in templates],
            }
    return snapshots


def _fallback_templates(target_type: str, objects: list, category_for) -> dict[int, list[ChecklistTemplate]]:
    wanted = {category_for(obj) for obj in objects}
    templates = (
        ChecklistTemplate.objects.filter(
            target_type=target_type,
            is_active=True,
            category_key__in=[category for category, _checklist_type in wanted],
            checklist_type__in=[checklist_type for _category, checklist_type in wanted],
        )
        .prefetch_related("items")
        .order_by("name")
    )
    templates_by_key: dict[tuple[str, str], list[ChecklistTemplate]] = {}
    for template in templates:
        templates_by_key.setdefault((template.category_key, template.checklist_type), []).append(template)
    return {obj.id: templates_by_key.get(category_for(obj), []) for obj in objects}


def _empty_checklist() -> dict:
    return {
        "total": 0,
        "completed": 0,
        "open": 0,
        "percent_complete": 0,
        "template_names": [],
    }


def _percent(completed: int, total: int) -> int:
    if not total:
        return 100
    return round((completed / total) * 100)


def _critical_status_reason(target_type: str, item, status: str) -> str:
    if target_type == "shed":
        if item.status == Shed.Status.WISH_LIST:
            return "Shed is still in wishlist"
        if item.status in {Shed.Status.TO_ORDER, Shed.Status.ORDERED} and not item.load_id:
            return "Load-ready shed is not assigned to a load"
    elif not getattr(item, "load_id", None):
        return "Item is not assigned to a load"
    return ""


def _critical_severity(ship_date: date | None, open_count: int, reason: str) -> str:
    if not ship_date:
        return "danger"
    days_until_ship = (ship_date - timezone.localdate()).days
    if days_until_ship <= 7 and (open_count or reason):
        return "danger"
    return "warning"


def _critical_sort(row: dict) -> int:
    if row["severity"] == "danger":
        return 0
    if row["severity"] == "warning":
        return 1
    return 2


def _item_ship_date(item) -> date | None:
    load = getattr(item, "load", None)
    if load and load.pickup_date:
        return load.pickup_date
    return getattr(item, "pickup_date", None) or getattr(item, "order_date", None)


def _item_url(target_type: str, item) -> str:
    if target_type == "shed":
        return reverse("edit_shed", args=[item.id])
    if target_type == "shade_structure":
        return reverse("edit_shade_structure", args=[item.id])
    return ""


def _add_date_node(builder: GraphBuilder, value: date, label_prefix: str) -> None:
    value_iso = _iso(value)
    builder.add_node(f"date:{value_iso}", "date", f"{label_prefix} {value_iso}", status=value_iso, metadata={"date": value_iso})


def _filter_sheds(qs, allowed_store_ids, filters):
    qs = qs.filter(contained_in_shed__isnull=True)
    qs = _apply_store_scope(qs, allowed_store_ids)
    if not filters["include_completed"] and filters["status"] != Shed.Status.SOLD:
        qs = qs.exclude(status=Shed.Status.SOLD)
    if filters["item_types"] and "shed" not in filters["item_types"]:
        return qs.none()
    if filters["status"] == "pipeline":
        qs = qs.filter(status__in=PIPELINE_STATUSES)
    elif filters["status"] == "inventory_pipeline":
        qs = qs.filter(status__in=INVENTORY_PIPELINE_STATUSES)
    elif filters["status"]:
        qs = qs.filter(status=filters["status"])
    if filters["store_id"]:
        qs = qs.filter(store_id=filters["store_id"])
    if filters["load_id"]:
        qs = qs.filter(load_id=filters["load_id"])
    if filters["customer_code"]:
        qs = qs.filter(customer_code__icontains=filters["customer_code"])
    if filters["query"]:
        query = filters["query"]
        search = Q(serial__icontains=query) | Q(customer_code__icontains=query)
        search |= _load_search_query(query)
        qs = qs.filter(search)
    if filters["unassigned_only"]:
        qs = qs.filter(load__isnull=True).exclude(status=Shed.Status.INVENTORY)
    if (
        filters["scope"] == "active"
        and filters["status"] != Shed.Status.SOLD
        and not filters["include_completed"]
    ):
        qs = qs.exclude(load__isnull=True, status=Shed.Status.SOLD)
    qs = _apply_scope(qs, filters, "load__received_date")
    qs = _apply_date_window(qs, filters, ["pickup_date", "order_date", "load__pickup_date", "load__received_date"])
    return qs.order_by("status", "serial", "id")


def _filter_structures(qs, allowed_store_ids, filters):
    qs = qs.filter(contained_in_shed__isnull=True)
    qs = _apply_store_scope(qs, allowed_store_ids)
    if filters["item_types"] and "shade_structure" not in filters["item_types"]:
        return qs.none()
    if filters["store_id"]:
        qs = qs.filter(store_id=filters["store_id"])
    if filters["load_id"]:
        qs = qs.filter(load_id=filters["load_id"])
    if filters["customer_code"]:
        qs = qs.filter(customer_code__icontains=filters["customer_code"])
    if filters["query"]:
        query = filters["query"]
        search = Q(serial__icontains=query) | Q(customer_code__icontains=query)
        search |= _load_search_query(query)
        qs = qs.filter(search)
    if filters["unassigned_only"]:
        qs = qs.filter(load__isnull=True)
    qs = _apply_scope(qs, filters, "load__received_date")
    qs = _apply_date_window(qs, filters, ["order_date", "load__pickup_date", "load__received_date"])
    return qs.order_by("serial", "id")


def _filter_extra_items(qs, allowed_store_ids, filters):
    qs = _apply_store_scope(qs, allowed_store_ids)
    if filters["item_types"] and "extra_load_item" not in filters["item_types"]:
        return qs.none()
    if filters["store_id"]:
        qs = qs.filter(store_id=filters["store_id"])
    if filters["load_id"]:
        qs = qs.filter(load_id=filters["load_id"])
    if filters["customer_code"]:
        qs = qs.filter(customer_code__icontains=filters["customer_code"])
    if filters["query"]:
        query = filters["query"]
        search = (
            Q(serial__icontains=query)
            | Q(name__icontains=query)
            | Q(customer_code__icontains=query)
            | Q(po_line_items__sku__icontains=query)
            | Q(po_line_items__vendor__icontains=query)
            | _load_search_query(query)
        )
        qs = qs.filter(search).distinct()
    if filters["unassigned_only"]:
        qs = qs.filter(load__isnull=True)
    qs = _apply_scope(qs, filters, "load__received_date")
    qs = _apply_date_window(qs, filters, ["load__pickup_date", "load__received_date"])
    return qs.order_by("category", "name", "id")


def _filter_shed_parts(qs, allowed_store_ids, filters):
    qs = qs.filter(shed__contained_in_shed__isnull=True)
    qs = _apply_store_scope(qs, allowed_store_ids, store_path="shed__store_id")
    if not filters["include_completed"]:
        qs = qs.exclude(shed__status=Shed.Status.SOLD)
    if filters["item_types"] and "shed_shipment_part" not in filters["item_types"]:
        return qs.none()
    if filters["store_id"]:
        qs = qs.filter(shed__store_id=filters["store_id"])
    if filters["load_id"]:
        qs = qs.filter(load_id=filters["load_id"])
    if filters["customer_code"]:
        qs = qs.filter(shed__customer_code__icontains=filters["customer_code"])
    if filters["query"]:
        query = filters["query"]
        search = (
            Q(part_name__icontains=query)
            | Q(shed__serial__icontains=query)
            | Q(shed__customer_code__icontains=query)
            | _load_search_query(query)
        )
        qs = qs.filter(search)
    if filters["unassigned_only"]:
        qs = qs.filter(load__isnull=True)
    qs = _apply_scope(qs, filters, "load__received_date")
    qs = _apply_date_window(qs, filters, ["load__pickup_date", "load__received_date"])
    return qs.order_by("shed__serial", "part_name", "id")


def _filter_loads(qs, visible_load_ids: set[int], allowed_store_ids, filters):
    if filters["load_id"]:
        qs = qs.filter(id=filters["load_id"])
    elif allowed_store_ids is not None:
        qs = qs.filter(id__in=visible_load_ids)
    if filters["unassigned_only"]:
        qs = qs.none()
    qs = _apply_scope(qs, filters, "received_date")
    qs = _apply_date_window(qs, filters, ["pickup_date", "received_date"])
    return qs.order_by("-year", "-load_number")


def _apply_store_scope(qs, allowed_store_ids, *, store_path: str = "store_id"):
    if allowed_store_ids is None:
        return qs
    return qs.filter(Q(**{f"{store_path}__in": allowed_store_ids}) | Q(**{f"{store_path}__isnull": True}))


def _apply_scope(qs, filters, received_date_path: str):
    scope = filters["scope"]
    if scope == "active" and (
        filters["include_completed"] or filters["status"] == Shed.Status.SOLD
    ):
        return qs
    if scope == "active":
        return qs.filter(**{f"{received_date_path}__isnull": True})
    if scope == "received":
        return qs.filter(**{f"{received_date_path}__isnull": False})
    return qs


def _apply_date_window(qs, filters, field_names: list[str]):
    start = filters["date_from"]
    end = filters["date_to"]
    if not start and not end:
        return qs
    query = Q()
    for field_name in field_names:
        clause = Q()
        if start:
            clause &= Q(**{f"{field_name}__gte": start})
        if end:
            clause &= Q(**{f"{field_name}__lte": end})
        query |= clause
    return qs.filter(query)


def parse_load_label(value: str) -> tuple[int | None, int] | None:
    """Read "2027-3", "2027 Load #3" or "Load 3" as (year or None, load number)."""
    year_and_number = re.fullmatch(
        r"(?:(?:truck\s+)?load\s*#?\s*)?"
        r"(?P<year>\d{4})\s*"
        r"(?:[-/]\s*|(?:truck\s+)?load\s*#?\s*)"
        r"(?P<number>\d+)",
        value.strip(),
        flags=re.IGNORECASE,
    )
    if year_and_number:
        return int(year_and_number.group("year")), int(year_and_number.group("number"))

    number_only = re.fullmatch(
        r"(?:truck\s+)?load(?:\s*#\s*|\s+)(?P<number>\d+)",
        value.strip(),
        flags=re.IGNORECASE,
    )
    if number_only:
        return None, int(number_only.group("number"))
    return None


def _load_search_query(value: str) -> Q:
    """Match only recognizable load labels, never digits embedded in another identifier."""
    label = parse_load_label(value)
    if label is None:
        return Q(pk__in=[])
    year, number = label
    query = Q(load__load_number=number)
    return query if year is None else query & Q(load__year=year)


def _parse_filters(params) -> dict:
    item_types = set(params.getlist("type") or params.getlist("item_type"))
    if not item_types and params.get("types"):
        item_types = {value for value in params.get("types", "").split(",") if value}
    return {
        "scope": params.get("scope", "active").strip().lower()
        if params.get("scope", "active").strip().lower() in {"active", "all", "received"}
        else "active",
        "item_types": item_types,
        "status": params.get("status", "").strip(),
        "store_id": _to_int(params.get("store")),
        "load_id": _to_int(params.get("load")),
        "customer_code": params.get("customer", "").strip(),
        "query": params.get("q", "").strip(),
        "date_from": _parse_date(params.get("date_from")),
        "date_to": _parse_date(params.get("date_to")),
        "warnings_only": _is_truthy(params.get("warnings_only")),
        "unassigned_only": _is_truthy(params.get("unassigned_only")),
        "include_completed": _is_truthy(params.get("include_completed")),
    }


def _allowed_store_ids(user) -> set[int] | None:
    if user.is_staff or user.is_superuser:
        return None
    stores = get_user_stores(user)
    if not stores.exists():
        return None
    return set(stores.values_list("id", flat=True))


def _store_queryset(allowed_store_ids):
    qs = Store.objects.filter(active=True)
    if allowed_store_ids is not None:
        qs = qs.filter(Q(id__in=allowed_store_ids) | Q(is_logistics_hub=True))
    return qs


def _filter_store(store_id: int, filters: dict) -> bool:
    return not filters["store_id"] or store_id == filters["store_id"]


def _item_severity(load_id: int | None, status: str) -> str:
    if status in {Shed.Status.ORDERED, Shed.Status.TO_ORDER} and not load_id:
        return "warning"
    return "normal"


def _ignore_missing_load(item) -> bool:
    return isinstance(item, Shed) and item.status == Shed.Status.INVENTORY


def _severity_rank(value: str) -> int:
    return {"normal": 0, "warning": 1, "danger": 2}.get(value, 0)


def _iso(value: date | None) -> str:
    return value.isoformat() if value else ""


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _to_int(value: str | None) -> int | None:
    try:
        return int(value) if value else None
    except (TypeError, ValueError):
        return None


def _is_truthy(value: str | None) -> bool:
    return str(value).lower() in {"1", "true", "yes", "on"}


def _warnings_only_payload(builder: GraphBuilder) -> dict:
    warning_nodes = {node["id"] for node in builder.nodes.values() if node["severity"] in {"warning", "danger"}}
    connected_edges = [
        edge
        for edge in builder.edges.values()
        if edge["source"] in warning_nodes or edge["target"] in warning_nodes
    ]
    connected_node_ids = set(warning_nodes)
    for edge in connected_edges:
        connected_node_ids.add(edge["source"])
        connected_node_ids.add(edge["target"])
    return {
        "nodes": [node for node in builder.nodes.values() if node["id"] in connected_node_ids],
        "edges": connected_edges,
        "summary": builder.summary,
        "burndown": builder.burndown,
        "critical_path": builder.critical_path,
    }

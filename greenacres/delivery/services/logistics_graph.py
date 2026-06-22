from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from delivery.validators import LoadValidator
from django.db.models import Q
from django.urls import reverse
from inventory.calendar_utils import assign_load_calendar_dates
from inventory.models import ExtraLoadItem, Shed, ShedShipmentPart, ShadeStructure, TruckLoad
from lot.models import LotMoveTask
from stores.helpers import get_user_stores
from stores.models import Store


DATE_FORMAT = "%Y-%m-%d"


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
        }
    )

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
        }


def build_logistics_graph(user, params) -> dict:
    filters = _parse_filters(params)
    allowed_store_ids = _allowed_store_ids(user)
    builder = GraphBuilder()

    stores = _store_queryset(allowed_store_ids)
    for store in stores:
        if _filter_store(store.id, filters):
            builder.add_node(
                f"store:{store.id}",
                "store",
                store.name,
                status="active" if store.active else "inactive",
                metadata={"store_id": store.id, "store_code": store.code},
            )

    sheds = list(_filter_sheds(Shed.objects.select_related("load", "store", "current_lot_zone"), allowed_store_ids, filters))
    structures = list(_filter_structures(ShadeStructure.objects.select_related("load", "store"), allowed_store_ids, filters))
    extra_items = list(_filter_extra_items(ExtraLoadItem.objects.select_related("load", "store"), allowed_store_ids, filters))
    shed_parts = list(_filter_shed_parts(ShedShipmentPart.objects.select_related("load", "shed", "shed__store"), allowed_store_ids, filters))

    visible_load_ids = {
        item.load_id
        for item in [*sheds, *structures, *extra_items, *shed_parts]
        if item.load_id
    }
    loads = list(_filter_loads(TruckLoad.objects.all(), visible_load_ids, allowed_store_ids, filters))
    visible_load_ids.update(load.id for load in loads)
    calendar_dates_by_load_id = assign_load_calendar_dates(loads)

    for load in loads:
        _add_load(builder, load, calendar_dates_by_load_id.get(load.id))

    for shed in sheds:
        _add_shed(builder, shed)
    for structure in structures:
        _add_structure(builder, structure)
    for item in extra_items:
        _add_extra_item(builder, item)
    for part in shed_parts:
        _add_shed_part(builder, part)

    visible_shed_ids = {shed.id for shed in sheds}
    _add_lot_move_tasks(builder, visible_shed_ids)
    _add_load_warnings(builder, loads)

    if filters["warnings_only"]:
        return _warnings_only_payload(builder)
    return builder.as_payload()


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
        },
    )
    if load.pickup_date:
        _add_date_node(builder, load.pickup_date, "Pickup")
        builder.add_edge(node_id, f"date:{_iso(load.pickup_date)}", "scheduled_for_pickup", label="pickup")
    if load.received_date:
        _add_date_node(builder, load.received_date, "Received")
        builder.add_edge(node_id, f"date:{_iso(load.received_date)}", "received_on_load", label="received")


def _add_shed(builder: GraphBuilder, shed: Shed) -> None:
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
            "lot_zone": str(shed.current_lot_zone) if shed.current_lot_zone_id else "",
        },
    )
    _connect_common_item(builder, node_id, shed, shed.customer_code)
    if shed.current_lot_zone_id:
        zone_id = f"lot_zone:{shed.current_lot_zone_id}"
        builder.add_node(zone_id, "lot_zone", str(shed.current_lot_zone), metadata={"lot_zone_id": shed.current_lot_zone_id})
        builder.add_edge(node_id, zone_id, "in_lot_zone", label="located in")
    if shed.status == Shed.Status.SOLD:
        builder.summary["completed"] += 1


def _add_structure(builder: GraphBuilder, structure: ShadeStructure) -> None:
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
        },
    )
    _connect_common_item(builder, node_id, structure, structure.customer_code)


def _add_extra_item(builder: GraphBuilder, item: ExtraLoadItem) -> None:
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
    else:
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


def _add_date_node(builder: GraphBuilder, value: date, label_prefix: str) -> None:
    value_iso = _iso(value)
    builder.add_node(f"date:{value_iso}", "date", f"{label_prefix} {value_iso}", status=value_iso, metadata={"date": value_iso})


def _filter_sheds(qs, allowed_store_ids, filters):
    qs = qs.filter(contained_in_shed__isnull=True)
    qs = _apply_store_scope(qs, allowed_store_ids)
    if filters["item_types"] and "shed" not in filters["item_types"]:
        return qs.none()
    if filters["status"]:
        qs = qs.filter(status=filters["status"])
    if filters["store_id"]:
        qs = qs.filter(store_id=filters["store_id"])
    if filters["load_id"]:
        qs = qs.filter(load_id=filters["load_id"])
    if filters["customer_code"]:
        qs = qs.filter(customer_code__icontains=filters["customer_code"])
    if filters["unassigned_only"]:
        qs = qs.filter(load__isnull=True)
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
    if filters["unassigned_only"]:
        qs = qs.filter(load__isnull=True)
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
    if filters["unassigned_only"]:
        qs = qs.filter(load__isnull=True)
    qs = _apply_date_window(qs, filters, ["load__pickup_date", "load__received_date"])
    return qs.order_by("category", "name", "id")


def _filter_shed_parts(qs, allowed_store_ids, filters):
    qs = qs.filter(shed__contained_in_shed__isnull=True)
    qs = _apply_store_scope(qs, allowed_store_ids, store_path="shed__store_id")
    if filters["item_types"] and "shed_shipment_part" not in filters["item_types"]:
        return qs.none()
    if filters["store_id"]:
        qs = qs.filter(shed__store_id=filters["store_id"])
    if filters["load_id"]:
        qs = qs.filter(load_id=filters["load_id"])
    if filters["customer_code"]:
        qs = qs.filter(shed__customer_code__icontains=filters["customer_code"])
    if filters["unassigned_only"]:
        qs = qs.filter(load__isnull=True)
    qs = _apply_date_window(qs, filters, ["load__pickup_date", "load__received_date"])
    return qs.order_by("shed__serial", "part_name", "id")


def _filter_loads(qs, visible_load_ids: set[int], allowed_store_ids, filters):
    if filters["load_id"]:
        qs = qs.filter(id=filters["load_id"])
    elif allowed_store_ids is not None:
        qs = qs.filter(id__in=visible_load_ids)
    if filters["unassigned_only"]:
        qs = qs.none()
    qs = _apply_date_window(qs, filters, ["pickup_date", "received_date"])
    return qs.order_by("-year", "-load_number")


def _apply_store_scope(qs, allowed_store_ids, *, store_path: str = "store_id"):
    if allowed_store_ids is None:
        return qs
    return qs.filter(Q(**{f"{store_path}__in": allowed_store_ids}) | Q(**{f"{store_path}__isnull": True}))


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


def _parse_filters(params) -> dict:
    item_types = set(params.getlist("type") or params.getlist("item_type"))
    if not item_types and params.get("types"):
        item_types = {value for value in params.get("types", "").split(",") if value}
    return {
        "item_types": item_types,
        "status": params.get("status", "").strip(),
        "store_id": _to_int(params.get("store")),
        "load_id": _to_int(params.get("load")),
        "customer_code": params.get("customer", "").strip(),
        "date_from": _parse_date(params.get("date_from")),
        "date_to": _parse_date(params.get("date_to")),
        "warnings_only": _is_truthy(params.get("warnings_only")),
        "unassigned_only": _is_truthy(params.get("unassigned_only")),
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
        qs = qs.filter(id__in=allowed_store_ids)
    return qs


def _filter_store(store_id: int, filters: dict) -> bool:
    return not filters["store_id"] or store_id == filters["store_id"]


def _item_severity(load_id: int | None, status: str) -> str:
    if status in {Shed.Status.ORDERED, Shed.Status.TO_ORDER} and not load_id:
        return "warning"
    return "normal"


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
    }

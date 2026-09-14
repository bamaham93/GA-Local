from __future__ import annotations

from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils import timezone

from delivery.models import LogisticsLane
from inventory.models import (
    ExtraLoadItem,
    Shed,
    ShedShipmentPart,
    ShadeStructure,
    TruckLoad,
)
from leadtime.models import Manufacturer


def manufacturer_indexes():
    manufacturers = list(Manufacturer.objects.all().order_by("name"))
    return (
        manufacturers,
        {row.code.strip().upper(): row for row in manufacturers},
        {row.name.strip().upper(): row for row in manufacturers},
    )


def item_manufacturers(item_type, item, manufacturer_by_code, manufacturer_by_name):
    direct = getattr(item, "manufacturer", None)
    if direct:
        return [direct]
    if item_type == "shed_shipment_part":
        return item_manufacturers(
            "shed", item.shed, manufacturer_by_code, manufacturer_by_name
        )
    if item_type == "shed":
        serial = (item.serial or "").upper()
        if serial.startswith("LS") and manufacturer_by_code.get("LANSTR"):
            return [manufacturer_by_code["LANSTR"]]
        if serial.startswith("GR") and manufacturer_by_code.get("LANCO"):
            return [manufacturer_by_code["LANCO"]]
    if item_type == "shade_structure" and manufacturer_by_code.get("COULAN"):
        return [manufacturer_by_code["COULAN"]]
    if item_type == "extra_load_item":
        matched = {}
        for line in item.po_line_items.all():
            vendor = (line.vendor or "").strip().upper()
            manufacturer = manufacturer_by_code.get(
                vendor
            ) or manufacturer_by_name.get(vendor)
            if manufacturer:
                matched[manufacturer.id] = manufacturer
        return sorted(matched.values(), key=lambda manufacturer: manufacturer.name)
    return []


def flow_path(manufacturer: Manufacturer, store) -> list[str]:
    path = [f"manufacturer:{manufacturer.id}"]
    if not store:
        return path
    hub = store.default_logistics_hub
    if hub and hub.id != store.id:
        path.append(f"store:{hub.id}")
    path.append(f"store:{store.id}")
    return path


def load_route_paths(load: TruckLoad) -> list[list[str]]:
    _, manufacturer_by_code, manufacturer_by_name = manufacturer_indexes()
    item_rows = []
    item_rows.extend(
        ("shed", item, item.store)
        for item in Shed.objects.filter(
            Q(load=load) | Q(contained_in_shed__load=load)
        ).select_related("manufacturer", "store", "store__default_logistics_hub")
    )
    item_rows.extend(
        ("shade_structure", item, item.store)
        for item in ShadeStructure.objects.filter(
            Q(load=load) | Q(contained_in_shed__load=load)
        ).select_related("manufacturer", "store", "store__default_logistics_hub")
    )
    item_rows.extend(
        ("extra_load_item", item, item.store)
        for item in ExtraLoadItem.objects.filter(
            Q(load=load) | Q(contained_in_sheds__load=load)
        )
        .select_related("manufacturer", "store", "store__default_logistics_hub")
        .prefetch_related("po_line_items")
        .distinct()
    )
    item_rows.extend(
        ("shed_shipment_part", item, item.shed.store)
        for item in ShedShipmentPart.objects.filter(
            Q(load=load) | Q(contained_in_sheds__load=load)
        )
        .select_related(
            "shed",
            "shed__manufacturer",
            "shed__store",
            "shed__store__default_logistics_hub",
        )
        .distinct()
    )

    paths = []
    seen = set()
    for item_type, item, store in item_rows:
        for manufacturer in item_manufacturers(
            item_type, item, manufacturer_by_code, manufacturer_by_name
        ):
            path = tuple(flow_path(manufacturer, store))
            if len(path) > 1 and path not in seen:
                seen.add(path)
                paths.append(list(path))
    return paths


def valid_next_lanes_for_load(load: TruckLoad):
    paths = load_route_paths(load)
    if not paths:
        return LogisticsLane.objects.none()

    allowed_pairs = {
        (source, target)
        for path in paths
        for source, target in zip(path, path[1:])
    }
    lanes = [
        lane
        for lane in LogisticsLane.objects.filter(active=True)
        if (lane.start_location_key, lane.end_location_key) in allowed_pairs
    ]
    if load.current_lane_id:
        lanes = [
            lane
            for lane in lanes
            if lane.start_location_key == load.current_lane.end_location_key
        ]
    else:
        first_pairs = {(path[0], path[1]) for path in paths}
        lanes = [
            lane
            for lane in lanes
            if (lane.start_location_key, lane.end_location_key) in first_pairs
        ]
    return lanes


def advance_load_lane(load: TruckLoad, lane: LogisticsLane) -> None:
    if load.received_date:
        raise ValidationError("A received load cannot be advanced to another lane.")
    lane.full_clean()
    valid_ids = {candidate.id for candidate in valid_next_lanes_for_load(load)}
    if lane.id not in valid_ids:
        raise ValidationError("That lane is not the next valid segment for this load.")
    load.current_lane = lane
    load.lane_updated_at = timezone.now()
    load.save(update_fields=["current_lane", "lane_updated_at"])

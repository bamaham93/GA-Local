"""Build one person's store digest: the data for each section they get.

Every builder returns ``None`` when it has nothing to show, so the email
leaves that section out.  A person with nothing in any section gets no email.

Sheds count by the store they belong to.  Set Tags have no store, so their
section covers every store.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from zoneinfo import ZoneInfo

from django.db.models import Q, Sum

from .sections import SECTIONS, SECTIONS_BY_KEY

#: Dates in the email are shown in the stores' own time zone.
DIGEST_TIME_ZONE = ZoneInfo("America/New_York")

STOCK_CUSTOMER_CODE = "GAGA"
SOLD_ROW_LIMIT = 40
SET_TAG_ROW_LIMIT = 15
MISMATCH_SERIAL_LIMIT = 25


def local(dt: datetime) -> datetime:
    return dt.astimezone(DIGEST_TIME_ZONE)


def local_date(dt: datetime) -> date:
    return local(dt).date()


def fmt_date(value: date) -> str:
    return f"{value:%a %b} {value.day}"


def fmt_datetime(dt: datetime) -> str:
    value = local(dt)
    hour = value.strftime("%I").lstrip("0")
    return f"{fmt_date(value.date())}, {hour}:{value:%M %p}"


def _plural(count: int, one: str, many: str | None = None) -> str:
    return f"{count} {one if count == 1 else (many or one + 's')}"


def _is_stock(shed) -> bool:
    return (shed.customer_code or "").strip().upper() == STOCK_CUSTOMER_CODE


def _size(shed) -> str:
    return f"{shed.width}x{shed.length}"


@dataclass
class StoreBlock:
    store: object
    anchor: str
    sections: list = field(default_factory=list)  # (Section, data)


@dataclass
class Digest:
    start: datetime
    end: datetime
    store_blocks: list
    global_sections: list  # (Section, data)

    @property
    def is_empty(self) -> bool:
        return not any(block.sections for block in self.store_blocks) and not (
            self.global_sections
        )

    @property
    def store_names(self) -> list[str]:
        return [block.store.name for block in self.store_blocks if block.sections]

    @property
    def period_label(self) -> str:
        start, end = local_date(self.start), local_date(self.end)
        if start.year != end.year:
            return f"{start:%b} {start.day}, {start.year} to {end:%b} {end.day}, {end.year}"
        return f"{start:%b} {start.day} to {end:%b} {end.day}, {end.year}"


# ---------------------------------------------------------------------------
# Per-store sections
# ---------------------------------------------------------------------------


def _pipeline_sheds(store):
    from inventory.models import Shed

    return (
        Shed.objects.filter(
            store=store, status__in=[Shed.Status.TO_ORDER, Shed.Status.ORDERED]
        )
        .select_related("load", "contained_in_shed__load")
        .order_by("serial", "pk")
    )


def _shed_load(shed):
    """The load a shed travels on; a kit inside another shed uses that shed's."""
    if shed.load_id:
        return shed.load
    if shed.contained_in_shed_id and shed.contained_in_shed.load_id:
        return shed.contained_in_shed.load
    return None


def _pipeline_furniture(store):
    from inventory.models import ExtraLoadItem

    return (
        ExtraLoadItem.objects.filter(
            store=store,
            category=ExtraLoadItem.Category.FURNITURE,
            load__isnull=False,
            load__received_date__isnull=True,
        )
        .filter(Q(received_quantity__isnull=True) | Q(received_quantity__lte=0))
        .select_related("load", "manufacturer")
        .order_by("name", "pk")
    )


def _against_target(difference: int, suffix: str = "") -> str:
    if difference < 0:
        return f"{-difference} below{suffix}"
    if difference > 0:
        return f"{difference} over{suffix}"
    return "on target" if suffix else "On target"


def build_bottom_line(store, **_):
    from inventory.models import Shed

    in_stock = Shed.objects.filter(store=store, status=Shed.Status.INVENTORY).count()
    stock_coming = sum(1 for shed in _pipeline_sheds(store) if _is_stock(shed))
    target = store.stock_shed_target or 0
    if not (in_stock or target or stock_coming):
        return None
    gap = in_stock - target
    after_pipeline = in_stock + stock_coming - target
    return {
        "in_stock": in_stock,
        "target": target,
        "gap": gap,
        "gap_text": _against_target(gap) if target else "-",
        "stock_coming": stock_coming,
        "after_pipeline": after_pipeline,
        "after_pipeline_text": _against_target(after_pipeline, suffix=" target"),
    }


def build_pipeline(store, *, today, **_):
    sheds = list(_pipeline_sheds(store))
    furniture = list(_pipeline_furniture(store))
    if not sheds and not furniture:
        return None

    loads = {}
    unassigned = []
    for shed in sheds:
        load = _shed_load(shed)
        if load is None:
            unassigned.append(shed)
            continue
        entry = loads.setdefault(load.pk, {"load": load, "sheds": [], "furniture": []})
        entry["sheds"].append(shed)
    for item in furniture:
        entry = loads.setdefault(
            item.load_id, {"load": item.load, "sheds": [], "furniture": []}
        )
        entry["furniture"].append(item)

    def _row(shed):
        return {
            "serial": shed.serial or "No serial",
            "size": _size(shed),
            "style": shed.get_style_display(),
            "kind": "Stock" if _is_stock(shed) else "Customer",
        }

    def _load_entry(entry):
        load = entry["load"]
        pickup = load.pickup_date
        late = bool(pickup and pickup < today and load.received_date is None)
        return {
            "title": f"{load.year} Load #{load.load_number}",
            "pickup": fmt_date(pickup) if pickup else "",
            "late": late,
            "sheds": [_row(shed) for shed in entry["sheds"]],
            "furniture": [
                {
                    "po": item.name,
                    "mfg": item.manufacturer.code if item.manufacturer_id else "",
                }
                for item in entry["furniture"]
            ],
        }

    scheduled = sorted(
        (entry for entry in loads.values() if entry["load"].pickup_date),
        key=lambda e: (e["load"].pickup_date, e["load"].year, e["load"].load_number),
    )
    planned = sorted(
        (entry for entry in loads.values() if not entry["load"].pickup_date),
        key=lambda e: (e["load"].year, e["load"].load_number),
    )
    stock = sum(1 for shed in sheds if _is_stock(shed))
    return {
        "stock_sheds": stock,
        "customer_sheds": len(sheds) - stock,
        "total_sheds": len(sheds),
        "furniture_pos": len(furniture),
        "scheduled": [_load_entry(entry) for entry in scheduled],
        "planned": [_load_entry(entry) for entry in planned],
        "unassigned": [_row(shed) for shed in unassigned],
    }


def build_sheds_sold(store, *, start, end, **_):
    from inventory.models import Shed, ShedStatusLog

    sold_at = {}
    for shed_id, timestamp in ShedStatusLog.objects.filter(
        new_status=Shed.Status.SOLD,
        timestamp__gte=start,
        timestamp__lt=end,
        shed__store=store,
    ).values_list("shed_id", "timestamp"):
        if shed_id not in sold_at or timestamp > sold_at[shed_id]:
            sold_at[shed_id] = timestamp
    # A shed moved back out of Sold since then is no longer a sale.
    sheds = list(
        Shed.objects.filter(pk__in=sold_at, status=Shed.Status.SOLD).order_by(
            "serial", "pk"
        )
    )
    if not sheds:
        return None
    sheds.sort(key=lambda shed: (sold_at[shed.pk], shed.serial))
    counts = defaultdict(int)
    for shed in sheds:
        counts[shed.sale_type] += 1
    rows = [
        {
            "serial": shed.serial or "No serial",
            "size": _size(shed),
            "style": shed.get_style_display(),
            "sale_type": shed.get_sale_type_display(),
            "sold": fmt_date(local_date(sold_at[shed.pk])),
        }
        for shed in sheds
    ]
    return {
        "total": len(sheds),
        "stock": counts[Shed.SaleType.STOCK],
        "customer_orders": counts[Shed.SaleType.CUSTOMER_ORDER],
        "unknown": counts[Shed.SaleType.UNKNOWN],
        "rows": rows[:SOLD_ROW_LIMIT],
        "more": max(len(rows) - SOLD_ROW_LIMIT, 0),
    }


STORE_BUILDERS = {
    "bottom_line": build_bottom_line,
    "pipeline": build_pipeline,
    "sheds_sold": build_sheds_sold,
}


# ---------------------------------------------------------------------------
# Sections shown once
# ---------------------------------------------------------------------------


def build_set_tags_sold(*, start, end, **_):
    from inventory.set_tag_models import SetTagItem, SetTagSale

    totals = (
        SetTagSale.objects.filter(sold_at__gte=start, sold_at__lt=end)
        .values("item_id")
        .annotate(pieces=Sum("quantity"))
    )
    sold = {row["item_id"]: row["pieces"] for row in totals}
    if not sold:
        return None
    items = SetTagItem.objects.in_bulk(list(sold))
    rows = sorted(
        (
            {
                "item": str(items[item_id]),
                "sold": pieces,
                "left": items[item_id].quantity_available,
            }
            for item_id, pieces in sold.items()
            if item_id in items
        ),
        key=lambda row: (-row["sold"], row["item"].lower()),
    )
    shown = rows[:SET_TAG_ROW_LIMIT]
    rest = rows[SET_TAG_ROW_LIMIT:]
    return {
        "pieces": sum(sold.values()),
        "items": len(rows),
        "rows": shown,
        "more_items": len(rest),
        "more_pieces": sum(row["sold"] for row in rest),
    }


def _effective(regular, sale):
    return sale if sale is not None else regular


def _price_summary(changes):
    """Count each item once, comparing its first old and last new price."""
    first, last = {}, {}
    for change in sorted(changes, key=lambda c: (c.changed_at, c.pk)):
        first.setdefault(change.object_id, change)
        last[change.object_id] = change
    on_sale = off_sale = lower = higher = 0
    for object_id, earliest in first.items():
        latest = last[object_id]
        was_on_sale = earliest.old_sale_price is not None
        now_on_sale = latest.new_sale_price is not None
        old = _effective(earliest.old_regular_price, earliest.old_sale_price)
        new = _effective(latest.new_regular_price, latest.new_sale_price)
        if now_on_sale and not was_on_sale:
            on_sale += 1
        elif was_on_sale and not now_on_sale:
            off_sale += 1
        elif old is not None and new is not None and new < old:
            lower += 1
        elif old is not None and new is not None and new > old:
            higher += 1
    parts = []
    if on_sale:
        parts.append(f"{on_sale} went on sale")
    if off_sale:
        parts.append(f"{off_sale} came off sale")
    if lower:
        parts.append(f"{lower} lowered")
    if higher:
        parts.append(f"{higher} raised")
    return parts


def build_price_changes(*, stores, start, end, **_):
    from .models import WebsitePriceChange

    window = WebsitePriceChange.objects.filter(
        changed_at__gte=start, changed_at__lt=end
    )
    lines = []
    shed_changes = defaultdict(list)
    for change in window.filter(
        kind=WebsitePriceChange.Kind.SHED, store__in=stores
    ).order_by("changed_at", "pk"):
        shed_changes[change.store_id].append(change)
    for store in stores:
        parts = _price_summary(shed_changes.get(store.pk, []))
        if parts:
            lines.append(f"{store.name} sheds: {', '.join(parts)}.")
    parts = _price_summary(window.filter(kind=WebsitePriceChange.Kind.SET_TAG))
    if parts:
        lines.append(f"Set Tags: {', '.join(parts)}.")
    if not lines:
        return None
    return {"lines": lines}


def build_website_mismatches(*, stores, **_):
    """Compare the last stored website read with inventory.

    Uses the listings the "Refresh website listings" job stored, so the digest
    never reads the website itself.  Without a stored read there is nothing to
    compare and the section is left out.
    """
    from inventory.models import Shed
    from webtools.InventoryInterface import (
        _resolve_serial,
        _serial_key,
        compare_shed_lists,
    )
    from webtools.listings_cache import get_listings
    from webtools.models import SerialAlias

    data, fetched_at = get_listings()
    if not data:
        return None
    listings = [*data.get("standard", []), *data.get("clearance", [])]
    if not listings:
        return None
    store_ids = {store.pk for store in stores}
    inventory = Shed.objects.filter(status=Shed.Status.INVENTORY)
    aliases = dict(
        SerialAlias.objects.filter(active=True).values_list(
            "photo_serial", "actual_serial"
        )
    )
    web_only, inventory_only, _ = compare_shed_lists(
        web_list=listings, inventory_list=inventory, alias_map=aliases
    )
    not_listed = sorted(
        (
            shed.serial
            for shed in inventory_only
            if shed.store_id in store_ids and shed.serial
        ),
    )
    # A listing may use a photo serial; look the sold shed up by the serial
    # it stands for.
    web_serials = {}
    for item in web_only:
        if not item.get("serial"):
            continue
        serial = _resolve_serial(item["serial"], aliases)
        if serial:
            web_serials[_serial_key(serial)] = serial
    known = {
        _serial_key(shed.serial): shed
        for shed in Shed.objects.exclude(serial="").filter(
            serial__in=[
                variant
                for serial in web_serials.values()
                for variant in {serial, serial.strip(), serial.strip().upper()}
            ]
        )
    }
    listed_sold = sorted(
        web_serials[key]
        for key, shed in known.items()
        if key in web_serials
        and shed.status == Shed.Status.SOLD
        and shed.store_id in store_ids
    )
    unmatched = sum(1 for key in web_serials if key not in known)
    if not (not_listed or listed_sold or unmatched):
        return None
    return {
        "fetched_at": fmt_datetime(fetched_at) if fetched_at else "",
        "not_listed": not_listed[:MISMATCH_SERIAL_LIMIT],
        "not_listed_more": max(len(not_listed) - MISMATCH_SERIAL_LIMIT, 0),
        "listed_sold": listed_sold[:MISMATCH_SERIAL_LIMIT],
        "listed_sold_more": max(len(listed_sold) - MISMATCH_SERIAL_LIMIT, 0),
        "unmatched": unmatched,
    }


GLOBAL_BUILDERS = {
    "set_tags_sold": build_set_tags_sold,
    "price_changes": build_price_changes,
    "website_mismatches": build_website_mismatches,
}


def build_digest(recipient, *, start: datetime, end: datetime) -> Digest:
    """Gather every section this recipient gets, leaving out empty ones."""
    wanted = [key for key in (recipient.sections or []) if key in SECTIONS_BY_KEY]
    stores = recipient.store_list()
    today = local_date(end)
    context = {"start": start, "end": end, "today": today, "stores": stores}

    store_blocks = []
    for store in stores:
        block = StoreBlock(store=store, anchor=f"store-{store.pk}")
        for section in SECTIONS:
            if section.per_store and section.key in wanted:
                data = STORE_BUILDERS[section.key](store, **context)
                if data is not None:
                    block.sections.append((section, data))
        store_blocks.append(block)

    global_sections = []
    for section in SECTIONS:
        if section.per_store or section.key not in wanted:
            continue
        if section.key != "set_tags_sold" and not stores:
            continue
        data = GLOBAL_BUILDERS[section.key](**context)
        if data is not None:
            global_sections.append((section, data))

    return Digest(
        start=start,
        end=end,
        store_blocks=[block for block in store_blocks if block.sections],
        global_sections=global_sections,
    )

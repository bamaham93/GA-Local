"""Find the CrossCut record behind a copied identifier (issue #708).

Reads only. Matches are exact apart from case and spacing, so one identifier never
quietly becomes another. When it fits several records, all of them come back and the
person picks one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from delivery.services.logistics_graph import (
    _allowed_store_ids,
    _apply_store_scope,
    parse_load_label,
)
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone
from inventory.models import ExtraLoadItem, ShadeStructure, Shed, TruckLoad
from inventory.set_tag_models import SetTagItem

MAX_LENGTH = 80  # The longest identifier field, SetTagItem's EBMS numbers.
MAX_CANDIDATES = 50
MAX_LOAD_NUMBER = 2**31 - 1

ARRIVED_STATUSES = (Shed.Status.INVENTORY, Shed.Status.SOLD)

EMPTY, INVALID, NO_MATCH, AMBIGUOUS, MATCHED = (
    "empty",
    "invalid",
    "none",
    "ambiguous",
    "matched",
)


@dataclass(frozen=True)
class Arrival:
    """When a truck or item got here, or is expected to. ``kind`` says which."""

    kind: str  # received, truck_received, arrived, estimated, unknown, cancelled
    on: date | None = None

    @property
    def label(self):
        return {
            "received": "Received",
            "truck_received": "Truck received",
            "arrived": "Received",
            "estimated": "Estimated arrival",
            "unknown": "Arrival",
            "cancelled": "Arrival",
        }[self.kind]

    @property
    def text(self):
        if self.kind == "cancelled":
            return "Cancelled"
        if self.kind == "arrived":
            return "Date not recorded"
        if self.kind == "unknown":
            return "Unknown"
        text = long_date(self.on)
        if self.kind == "truck_received":
            text += " (this item is not marked received)"
        elif self.kind == "estimated" and self.on < timezone.localdate():
            text += " (date has passed, not marked received)"
        return text


@dataclass(frozen=True)
class Shipment:
    """One truck carrying the record. A split shed or a PO can have several."""

    load: TruckLoad | None
    arrival: Arrival
    pickup: date | None = None
    name: str = ""

    @property
    def load_label(self):
        return load_number(self.load) if self.load else "Not assigned"

    @property
    def load_url(self):
        return reverse("review_load", args=[self.load.pk]) if self.load else ""

    @property
    def pickup_label(self):
        return "Pickup date" if self.arrival.kind == "received" else "Scheduled pickup"

    @property
    def pickup_text(self):
        return long_date(self.pickup) if self.pickup else "Unknown"

    @property
    def line(self):
        """``Load 2027-3, Est. Arrival 2/15``"""
        year = self.load.year if self.load else None
        on = short_date(self.arrival.on, year) if self.arrival.on else ""
        arrival = {
            "received": f"Received {on}",
            "truck_received": f"Truck Received {on}, Item Not Marked Received",
            "arrived": "Received (date not recorded)",
            "estimated": f"Est. Arrival {on}",
            "unknown": "Arrival Date Unknown",
            "cancelled": "Cancelled",
        }[self.arrival.kind]
        load = f"Load {self.load_label}" if self.load else "No Load Assigned"
        if not self.load and self.arrival.kind in {"arrived", "received"}:
            return arrival
        return f"{load}, {arrival}"


@dataclass(frozen=True)
class Output:
    slug: str
    label: str
    text: str


@dataclass
class Match:
    key: str
    type_label: str
    title: str
    matched_on: list[str]
    description: str = ""
    status: str = ""
    url: str = ""
    store: str = ""
    customer: str = ""
    # (slug, label, value) for every identifier recorded on this record.
    identifiers: list[tuple[str, str, str]] = field(default_factory=list)
    shipments: list[Shipment] = field(default_factory=list)
    # What a truck load carries.
    items: list[dict] = field(default_factory=list)
    notes: list[tuple[str, str]] = field(default_factory=list)

    @property
    def summary(self):
        """Enough to tell this record from the others in a list."""
        return " · ".join(
            part
            for part in (
                f"Customer {self.customer}" if self.customer else "",
                self.description,
                self.status,
                self.store,
                logistics_line(self.shipments),
            )
            if part
        )

    @property
    def outputs(self):
        return build_outputs(self)


@dataclass
class LookupResult:
    state: str
    query: str = ""
    match: Match | None = None
    candidates: list[Match] = field(default_factory=list)
    total: int = 0
    # The person picked this match from a list, so they can go back to it.
    chosen: bool = False

    @property
    def hidden_count(self):
        return self.total - len(self.candidates)


def short_date(value: date, year: int | None) -> str:
    """2/15, with the year when it is not the load's own year."""
    text = f"{value.month}/{value.day}"
    return text if value.year == year else f"{text}/{value.year}"


def long_date(value: date) -> str:
    return f"{value.month}/{value.day}/{value.year}"


def load_number(load) -> str:
    return f"{load.year}-{load.load_number}"


def normalize(value: str) -> str:
    return " ".join(value.split())


def is_identifier(value: str) -> bool:
    return (
        len(value) <= MAX_LENGTH
        and value.isprintable()
        and any(character.isalnum() for character in value)
    )


# --- Finding records --------------------------------------------------------------


def lookup(user, raw: str, choice: str = "") -> LookupResult:
    """Look up ``raw``. ``choice`` is the key of a candidate the person picked."""
    if not raw.strip():
        return LookupResult(EMPTY)
    query = normalize(raw)
    # A line break or tab means more than one thing was copied.
    if re.search(r"[\r\n\t]", raw.strip()) or not is_identifier(query):
        return LookupResult(INVALID)

    found = _find(query, _allowed_store_ids(user))
    if not found:
        return LookupResult(NO_MATCH, query)
    context = _Context(user)
    if choice and len(found) > 1:
        for record, matched_on in found:
            if _key(record) == choice:
                match = context.describe(record, matched_on)
                return LookupResult(MATCHED, query, match, total=1, chosen=True)
    if len(found) == 1:
        return LookupResult(MATCHED, query, context.describe(*found[0]), total=1)
    found.sort(key=_open_first)
    return LookupResult(
        AMBIGUOUS,
        query,
        candidates=[context.describe(*row) for row in found[:MAX_CANDIDATES]],
        total=len(found),
    )


KEY_PREFIXES = {
    Shed: "shed",
    ShadeStructure: "structure",
    ExtraLoadItem: "extra",
    SetTagItem: "set-tag",
    TruckLoad: "load",
}


def _key(record):
    return f"{KEY_PREFIXES[type(record)]}:{record.pk}"


def _open_first(row):
    """Unfinished work before history, then newest first."""
    record = row[0]
    if isinstance(record, TruckLoad):
        done = record.received_date is not None
    elif isinstance(record, Shed):
        done = record.status == Shed.Status.SOLD
    elif isinstance(record, ExtraLoadItem):
        done = not record.outstanding
    elif isinstance(record, SetTagItem):
        done = record.quantity_confirmed and not record.quantity_available
    else:
        done = bool(record.load and record.load.received_date)
    return done, -record.pk


def _find(query, allowed):
    searches = [
        (
            _apply_store_scope(_sheds(), allowed),
            {
                "Serial": "serial",
                "Customer ID": "customer_code",
                "PO number": "po_shipping_link__po_number",
            },
        ),
        (
            _apply_store_scope(_structures(), allowed),
            {"Serial": "serial", "Customer ID": "customer_code"},
        ),
        (
            _apply_store_scope(_extra_items(), allowed),
            {
                "PO number": "po_number",
                "Serial": "serial",
                "Customer ID": "customer_code",
            },
        ),
        (
            # Set Tags have no store. Everyone signed in can already list them.
            SetTagItem.objects.select_related("collection"),
            {
                "Invoice number": "ebms_invoice_number",
                "PO number": "ebms_po_number",
                "Set Tag item number": "item_number",
            },
        ),
    ]
    found = []
    for queryset, fields in searches:
        where = Q()
        for path in fields.values():
            where |= Q(**{f"{path}__iexact": query})
        for record in queryset.filter(where).order_by("pk"):
            matched_on = [
                label
                for label, path in fields.items()
                if _value(record, path).casefold() == query.casefold()
            ]
            found.append((record, matched_on))
    found += [(load, ["Truck load"]) for load in _find_loads(query, allowed)]
    return found


def _value(record, path):
    for name in path.split("__"):
        record = getattr(record, name, None)
    return record or ""


def _find_loads(query, allowed):
    label = parse_load_label(query)
    if label is None or label[1] > MAX_LOAD_NUMBER:
        return []
    year, number = label
    loads = TruckLoad.objects.filter(load_number=number)
    if year is not None:
        loads = loads.filter(year=year)
    if allowed is None:
        return list(loads)
    # As on the logistics map, a load shows when it carries something for their store.
    return [load for load in loads if any(_cargo(load, allowed))]


def _sheds():
    return Shed.objects.select_related(
        "load", "contained_in_shed__load", "po_shipping_link", "store"
    ).prefetch_related(
        "shipment_parts__load", "shipment_parts__contained_in_sheds__load"
    )


def _structures():
    return ShadeStructure.objects.select_related(
        "load", "contained_in_shed__load", "store"
    )


def _extra_items():
    return ExtraLoadItem.objects.select_related("load", "store").prefetch_related(
        "contained_in_sheds__load", "po_line_items"
    )


def _cargo(load, allowed):
    """(sheds, structures, extra items) on this truck, including what rides inside."""
    inside = Q(load__isnull=True, contained_in_shed__load=load)
    parts = Q(shipment_parts__load=load) | Q(
        shipment_parts__load__isnull=True,
        shipment_parts__contained_in_sheds__load=load,
    )
    sheds = _sheds().filter(Q(load=load) | inside | parts)
    structures = _structures().filter(Q(load=load) | inside)
    extras = _extra_items().filter(
        Q(load=load) | Q(load__isnull=True, contained_in_sheds__load=load),
        cancelled=False,
    )
    return tuple(
        list(_apply_store_scope(queryset, allowed).distinct().order_by("serial", "pk"))
        for queryset in (sheds, structures, extras)
    )


# --- Describing records -----------------------------------------------------------


class _Context:
    """Reads the shared delivery estimates once per lookup."""

    def __init__(self, user):
        # The same estimates as the Load Planning Dashboard and Loading Guide.
        from delivery.views import _dashboard_delivery_dates

        self.allowed = _allowed_store_ids(user)
        self.estimates = _dashboard_delivery_dates()

    def describe(self, record, matched_on) -> Match:
        describe = {
            Shed: self._shed,
            ShadeStructure: self._structure,
            ExtraLoadItem: self._extra,
            SetTagItem: self._set_tag,
            TruckLoad: self._load,
        }[type(record)]
        match = describe(record)
        match.matched_on = matched_on
        return match

    def _load_arrival(self, load):
        if load is None:
            return Arrival("unknown")
        if load.received_date:
            return Arrival("received", load.received_date)
        if estimate := self.estimates.get(load.pk):
            return Arrival("estimated", estimate)
        return Arrival("unknown")

    def _shipment(self, load, *, name="", pickup=None, arrived=False, waiting=False):
        """``arrived``: the item is here. ``waiting``: it is known not to be."""
        arrival = self._load_arrival(load)
        if arrival.kind == "received" and waiting:
            arrival = Arrival("truck_received", arrival.on)
        elif arrival.kind != "received" and arrived:
            arrival = Arrival("arrived")
        return Shipment(load, arrival, (load and load.pickup_date) or pickup, name)

    def _shed(self, shed):
        link = getattr(shed, "po_shipping_link", None)
        po_received = bool(
            link and link.received_quantity and link.received_quantity > 0
        )
        arrived = shed.status in ARRIVED_STATUSES or po_received
        state = {"arrived": arrived, "waiting": not arrived}
        parts = list(shed.shipment_parts.all())
        if parts:
            shipments = [
                self._shipment(
                    part.load or _host_load(part.contained_in_sheds.all()),
                    name=part.part_name or f"Part {number}",
                    **state,
                )
                for number, part in enumerate(parts, 1)
            ]
        else:
            shipments = [
                self._shipment(_carrier(shed), pickup=shed.pickup_date, **state)
            ]
        return Match(
            key=_key(shed),
            type_label="Shed",
            title=shed.serial,
            matched_on=[],
            description=f"{shed.width}x{shed.length} {shed.get_style_display()}",
            status=shed.get_status_display(),
            url=reverse("edit_shed", args=[shed.pk]),
            store=_store(shed),
            customer=shed.customer_code or "",
            identifiers=_identifiers(
                ("serial", "Serial", shed.serial),
                ("customer", "Customer ID", shed.customer_code),
                ("po", "PO number", link.po_number if link else ""),
                *_load_identifiers(shipments),
            ),
            shipments=shipments,
            notes=_inside([shed.contained_in_shed]),
        )

    def _structure(self, structure):
        shipments = [self._shipment(_carrier(structure))]
        return Match(
            key=_key(structure),
            type_label="Shade structure",
            title=structure.serial,
            matched_on=[],
            description=(
                f"{structure.width}x{structure.length} "
                f"{structure.get_structure_style_display()}"
            ),
            url=reverse("edit_shade_structure", args=[structure.pk]),
            store=_store(structure),
            customer=structure.customer_code or "",
            identifiers=_identifiers(
                ("serial", "Serial", structure.serial),
                ("customer", "Customer ID", structure.customer_code),
                *_load_identifiers(shipments),
            ),
            shipments=shipments,
            notes=_inside([structure.contained_in_shed]),
        )

    def _extra_shipment(self, item, *, name=""):
        load = item.load or _host_load(item.contained_in_sheds.all())
        if item.cancelled:
            return Shipment(load, Arrival("cancelled"), load and load.pickup_date, name)
        if item.received_at:
            received = Arrival("received", timezone.localtime(item.received_at).date())
            return Shipment(load, received, load and load.pickup_date, name)
        return self._shipment(
            load, name=name, arrived=item.is_received, waiting=item.outstanding
        )

    def _extra(self, item):
        shipments = [self._extra_shipment(item)]
        notes = _inside(item.contained_in_sheds.all())
        vendor_dates = sorted(
            {line.eta_date for line in item.po_line_items.all() if line.eta_date}
        )
        if vendor_dates and item.outstanding:
            # The vendor's date, which may be when it ships. Never shown as an arrival.
            notes.append(("PO line ETA", ", ".join(map(long_date, vendor_dates))))
        if item.cancelled:
            status = "Cancelled"
        else:
            status = "Received" if item.is_received else "Pending"
        return Match(
            key=_key(item),
            type_label=f"{item.get_category_display()} (extra load item)",
            title=item.name,
            matched_on=[],
            description=f"PO {item.po_number}" if item.po_number else "",
            status=status,
            url=reverse("extra_item_detail", args=[item.pk]),
            store=_store(item),
            customer=item.customer_code,
            identifiers=_identifiers(
                ("po", "PO number", item.po_number),
                ("serial", "Serial", item.serial),
                ("customer", "Customer ID", item.customer_code),
                *_load_identifiers(shipments),
            ),
            shipments=shipments,
            notes=notes,
        )

    def _set_tag(self, item):
        cargo = []
        if po_number := item.ebms_po_number.strip():
            cargo = list(
                _apply_store_scope(_extra_items(), self.allowed).filter(
                    po_number__iexact=po_number, cancelled=False
                )
            )
        shipments = [self._extra_shipment(extra, name=extra.name) for extra in cargo]
        stores = {_store(extra) for extra in cargo}
        return Match(
            key=_key(item),
            type_label="Set Tag",
            title=item.description,
            matched_on=[],
            description=" ".join(filter(None, [item.item_number, item.color])),
            status=(
                f"{item.quantity_available} available"
                if item.quantity_confirmed
                else "Stock count unknown"
            ),
            url=reverse("set_tag_detail", args=[item.pk]),
            store=stores.pop() if len(stores) == 1 else "",
            identifiers=_identifiers(
                ("invoice", "Invoice number", item.ebms_invoice_number),
                ("po", "PO number", item.ebms_po_number),
                ("item-number", "Set Tag item number", item.item_number),
                *_load_identifiers(shipments),
            ),
            shipments=shipments,
            notes=[("Location", item.location)] if item.location else [],
        )

    def _load(self, load):
        sheds, structures, extras = _cargo(load, self.allowed)
        items = [
            {
                "label": label,
                "customer": customer or "",
                "type": type_label,
                "url": reverse(url_name, args=[record.pk]),
            }
            for record, label, customer, type_label, url_name in (
                *((s, s.serial, s.customer_code, "Shed", "edit_shed") for s in sheds),
                *(
                    (
                        s,
                        s.serial,
                        s.customer_code,
                        "Shade structure",
                        "edit_shade_structure",
                    )
                    for s in structures
                ),
                *(
                    (
                        e,
                        " · ".join(filter(None, [e.name, e.po_number])),
                        e.customer_code,
                        e.get_category_display(),
                        "extra_item_detail",
                    )
                    for e in extras
                ),
            )
        ]
        stores = {_store(record) for record in (*sheds, *structures, *extras)}
        shipments = [self._shipment(load)]
        return Match(
            key=_key(load),
            type_label="Truck load",
            title=f"Load {load_number(load)}",
            matched_on=[],
            description=f"{len(items)} item{'' if len(items) == 1 else 's'}",
            url=reverse("review_load", args=[load.pk]),
            store=stores.pop() if len(stores) == 1 else "",
            identifiers=_load_identifiers(shipments),
            shipments=shipments,
            items=items,
        )


def _store(record):
    return record.store.name if record.store else ""


def _carrier(record):
    """A shed or structure riding inside another shed is on that shed's truck."""
    host = record.contained_in_shed
    return record.load or (host.load if host else None)


def _host_load(hosts):
    loads = {host.load for host in hosts if host.load_id}
    return loads.pop() if len(loads) == 1 else None


def _inside(hosts):
    serials = sorted(host.serial for host in hosts if host)
    return [("Ships inside", ", ".join(serials))] if serials else []


def _identifiers(*rows):
    return [row for row in rows if row[2]]


def _load_identifiers(shipments):
    loads = dict.fromkeys(load_number(s.load) for s in shipments if s.load)
    return [
        ("load" if index == 0 else f"load-{index + 1}", "Load number", number)
        for index, number in enumerate(loads)
    ]


# --- Text to paste ----------------------------------------------------------------


def logistics_line(shipments):
    """One line for all trucks. Parts are named only when they differ."""
    lines = dict.fromkeys(shipment.line for shipment in shipments)
    if len(lines) <= 1:
        return next(iter(lines), "")
    return "; ".join(
        f"{shipment.name}: {shipment.line}" if shipment.name else shipment.line
        for shipment in shipments
    )


def build_outputs(match: Match) -> list[Output]:
    line = logistics_line(match.shipments) or "No Load Recorded, Arrival Date Unknown"
    if match.store:
        line += f" ({match.store})"
    outputs = [Output("po-memo", "PO memo / logistics line", line)]
    if match.key.startswith("load:"):
        task = [line, *_pickup_lines(match)]
        task += [
            "- "
            + " · ".join(
                filter(
                    None,
                    [
                        item["type"],
                        item["label"],
                        item["customer"] and f"Customer {item['customer']}",
                    ],
                )
            )
            for item in match.items
        ]
    else:
        outputs.append(
            Output("arrival-note", "Invoice / customer arrival note", _note(match))
        )
        task = [
            f"Delivery / site prep: {_subject(match)}",
            *([f"Customer: {match.customer}"] if match.customer else []),
            line,
            *_pickup_lines(match),
            "Customer delivery appointment: confirm separately",
        ]
    outputs.append(Output("task-note", "Delivery / site prep task", "\n".join(task)))
    outputs += [
        Output(slug, f"{label} only", value) for slug, label, value in match.identifiers
    ]
    return outputs


def _subject(match):
    if match.type_label in {"Shed", "Shade structure"}:
        return f"{match.type_label} {match.title} ({match.description})"
    return " · ".join(filter(None, [match.title, match.description]))


def _pickup_lines(match):
    return list(
        dict.fromkeys(
            f"{shipment.pickup_label}: {shipment.pickup_text}"
            for shipment in match.shipments
        )
    )


def _note(match):
    if match.type_label in {"Shed", "Shade structure"}:
        subject = f"{match.type_label} {match.title}"
    else:
        subject = match.title
    where = f" at {match.store}" if match.store else ""
    shipments = match.shipments or [Shipment(None, Arrival("unknown"))]
    sentences = dict.fromkeys(
        _note_sentence(shipment.arrival, where) for shipment in shipments
    )
    if len(sentences) == 1:
        text = f"{subject}: {next(iter(sentences))}"
    else:
        text = f"{subject}: " + " ".join(
            f"{shipment.name}: {_note_sentence(shipment.arrival, where)}"
            for shipment in shipments
        )
    if all(shipment.arrival.kind == "cancelled" for shipment in shipments):
        return text
    return f"{text} This is not a delivery appointment."


def _note_sentence(arrival, where):
    if arrival.kind == "received":
        return f"Arrived{where} on {long_date(arrival.on)}."
    if arrival.kind == "arrived":
        return f"Has arrived{where}."
    if arrival.kind == "truck_received":
        return (
            f"The truck arrived{where} on {long_date(arrival.on)}. "
            "Receipt of this item is not confirmed yet."
        )
    if arrival.kind == "cancelled":
        return "Cancelled."
    if arrival.kind == "estimated":
        if arrival.on < timezone.localdate():
            return (
                f"Was estimated to arrive{where} on {long_date(arrival.on)}. "
                "Arrival is not confirmed yet."
            )
        return f"Estimated to arrive{where} on {long_date(arrival.on)}."
    return "Arrival date is not known yet."

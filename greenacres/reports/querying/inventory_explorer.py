# reports/querying/inventory_explorer.py
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Optional

from django.db.models import IntegerField, Q, QuerySet
from django.db.models.functions import Cast

from inventory.models import Shed


SCOPE_TO_STATUSES = {
    "inventory": [Shed.Status.INVENTORY],                 # inv
    "pipeline": [Shed.Status.TO_ORDER, Shed.Status.ORDERED],  # toord, ordd (excludes wl)
    "both": [Shed.Status.INVENTORY, Shed.Status.TO_ORDER, Shed.Status.ORDERED],
}

ALLOWED_FIELDS = {
    # “simple” filters
    "width": "width",
    "length": "length",
    "style": "style",
    "siding_color": "siding_color",
    "trim_color": "trim_color",
    "roofing_color": "roofing_color",
    "door_location": "door_location",
}


@dataclass(frozen=True)
class ExplorerParams:
    scope: str = "inventory"
    serial_contains: str = ""
    customer_code_contains: str = ""
    note_contains: str = ""

    # exact-match filters (AND/ALL)
    width: Optional[str] = None
    length: Optional[str] = None
    style: Optional[str] = None
    siding_color: Optional[str] = None
    trim_color: Optional[str] = None
    roofing_color: Optional[str] = None
    door_location: Optional[str] = None

    # options logic
    opt_all: tuple[int, ...] = ()       # shed must have ALL of these option IDs
    opt_exclude: tuple[int, ...] = ()   # shed must have NONE of these option IDs


def _clean_scope(scope: str) -> str:
    scope = (scope or "").strip().lower()
    return scope if scope in SCOPE_TO_STATUSES else "inventory"


def _parse_int_list(csv: str) -> tuple[int, ...]:
    if not csv:
        return ()
    out: list[int] = []
    for part in csv.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            out.append(int(part))
        except ValueError:
            continue
    return tuple(out)


def parse_params(get) -> ExplorerParams:
    scope = _clean_scope(get.get("scope", "inventory"))

    # simple exact filters
    kwargs = {}
    for key in ALLOWED_FIELDS.keys():
        val = (get.get(key) or "").strip()
        kwargs[key] = val or None

    return ExplorerParams(
        scope=scope,
        serial_contains=(get.get("serial") or "").strip(),
        customer_code_contains=(get.get("customer_code") or "").strip(),
        note_contains=(get.get("notes") or "").strip(),
        opt_all=_parse_int_list(get.get("opt_all", "")),
        opt_exclude=_parse_int_list(get.get("opt_exclude", "")),
        **kwargs,
    )


def build_queryset(params: ExplorerParams) -> QuerySet[Shed]:
    # Base: statuses per scope. Sold never included because it’s not in the scope sets.
    statuses = SCOPE_TO_STATUSES[_clean_scope(params.scope)]
    qs = Shed.objects.filter(status__in=statuses)

    # Optional: numeric sorting helpers for width/length if you ever need them later
    # (not required for your current default sort, but safe to keep around)
    qs = qs.annotate(
        width_i=Cast("width", IntegerField()),
        length_i=Cast("length", IntegerField()),
    )

    # Exact-match field filters (AND)
    for param_field, model_field in ALLOWED_FIELDS.items():
        value = getattr(params, param_field)
        if value:
            qs = qs.filter(**{model_field: value})

    # Simple search (AND with other filters)
    if params.serial_contains:
        qs = qs.filter(serial__icontains=params.serial_contains)
    if params.customer_code_contains:
        qs = qs.filter(customer_code__icontains=params.customer_code_contains)
    if params.note_contains:
        qs = qs.filter(notes__icontains=params.note_contains)

    # Option filters
    # Has ALL: require each option id to exist on the shed via through model option_links
    for opt_id in params.opt_all:
        qs = qs.filter(option_links__option_id=opt_id)

    # Exclude options: none of these may exist
    if params.opt_exclude:
        qs = qs.exclude(option_links__option_id__in=params.opt_exclude)

    return qs.distinct()

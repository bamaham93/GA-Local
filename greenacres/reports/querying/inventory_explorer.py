# reports/querying/inventory_explorer.py
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from django.db.models import IntegerField, Q, QuerySet
from django.db.models.functions import Cast, Trim, Upper
from inventory.models import Shed

SCOPE_TO_STATUSES = {
    "inventory": [Shed.Status.INVENTORY],  # inv
    "pipeline": [
        Shed.Status.TO_ORDER,
        Shed.Status.ORDERED,
    ],  # toord, ordd (excludes wl)
    "both": [Shed.Status.INVENTORY, Shed.Status.TO_ORDER, Shed.Status.ORDERED],
    "sold": [Shed.Status.SOLD],
}

ALLOWED_FIELDS = {
    # “simple” filters
    "width": "width",
    "length": "length",
    "style": "style",
    "lp_smart_siding": "lp_smart_siding",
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
    sold_year: Optional[int] = None
    sold_month: Optional[int] = None

    # exact-match filters (AND/ALL)
    width: Optional[str] = None
    length: Optional[str] = None
    style: Optional[str] = None
    lp_smart_siding: Optional[bool] = None
    siding_color: Optional[str] = None
    trim_color: Optional[str] = None
    roofing_color: Optional[str] = None
    door_location: Optional[str] = None

    # options logic
    opt_all: tuple[int, ...] = ()  # shed must have ALL of these option IDs
    opt_exclude: tuple[int, ...] = ()  # shed must have NONE of these option IDs


def _clean_scope(scope: str) -> str:
    scope = (scope or "").strip().lower()
    return scope if scope in SCOPE_TO_STATUSES else "inventory"


def _parse_int_values(values) -> tuple[int, ...]:
    out: list[int] = []
    for v in values:
        try:
            out.append(int(v))
        except (TypeError, ValueError):
            continue
    return tuple(out)


def parse_params(get) -> ExplorerParams:
    scope = _clean_scope(get.get("scope", "inventory"))

    kwargs = {}
    for key in ALLOWED_FIELDS.keys():
        if key == "lp_smart_siding":
            continue
        val = (get.get(key) or "").strip()
        kwargs[key] = val or None

    lp_smart_siding_raw = (get.get("lp_smart_siding") or "").strip().lower()
    lp_smart_siding = None
    if lp_smart_siding_raw == "true":
        lp_smart_siding = True
    elif lp_smart_siding_raw == "false":
        lp_smart_siding = False

    def _to_int(value, min_value=None, max_value=None):
        try:
            n = int(value)
        except (TypeError, ValueError):
            return None
        if min_value is not None and n < min_value:
            return None
        if max_value is not None and n > max_value:
            return None
        return n

    return ExplorerParams(
        scope=scope,
        serial_contains=(get.get("serial") or "").strip(),
        customer_code_contains=(get.get("customer_code") or "").strip(),
        note_contains=(get.get("notes") or "").strip(),
        sold_year=_to_int(get.get("year"), 1900, 9999),
        sold_month=_to_int(get.get("month"), 1, 12),
        lp_smart_siding=lp_smart_siding,
        # ✅ multi-select friendly
        opt_all=_parse_int_values(get.getlist("opt_all")),
        opt_exclude=_parse_int_values(get.getlist("opt_exclude")),
        **kwargs,
    )


def build_scope_queryset(params: ExplorerParams) -> QuerySet[Shed]:
    """Return a queryset filtered by scope and sold year/month only.

    All field-level filters (width, length, style, colours, options, text)
    are intentionally omitted — they are applied on the client side so that
    every shed in the scope is sent to the browser and filtering is instant
    without additional database round-trips.
    """
    scope = _clean_scope(params.scope)
    statuses = SCOPE_TO_STATUSES[scope]

    if scope == "pipeline":
        qs = (
            Shed.objects.filter(status__in=statuses)
            .annotate(customer_code_normalized=Upper(Trim("customer_code")))
            .filter(customer_code_normalized="GAGA")
        )
    elif scope == "both":
        qs = (
            Shed.objects.filter(
                Q(status=Shed.Status.INVENTORY)
                | (
                    Q(status__in=[Shed.Status.TO_ORDER, Shed.Status.ORDERED])
                    & Q(customer_code__isnull=False)
                )
            )
            .annotate(customer_code_normalized=Upper(Trim("customer_code")))
            .filter(
                Q(status=Shed.Status.INVENTORY) | Q(customer_code_normalized="GAGA")
            )
        )
    else:
        qs = Shed.objects.filter(status__in=statuses)

    if scope == "sold":
        if params.sold_year is not None:
            qs = qs.filter(pickup_date__year=params.sold_year)
        if params.sold_month is not None:
            qs = qs.filter(pickup_date__month=params.sold_month)

    return qs.distinct()


def build_queryset(params: ExplorerParams) -> QuerySet[Shed]:
    # Base: statuses per scope. Sold never included because it's not in the scope sets.
    scope = _clean_scope(params.scope)
    statuses = SCOPE_TO_STATUSES[scope]

    # Filter for GAGA customer codes in pipeline scopes
    # Normalize by trimming whitespace and uppercasing for case-insensitive comparison
    if scope == "pipeline":
        # Pipeline: only GAGA-coded TO_ORDER and ORDERED sheds
        qs = (
            Shed.objects.filter(status__in=statuses)
            .annotate(customer_code_normalized=Upper(Trim("customer_code")))
            .filter(customer_code_normalized="GAGA")
        )
    elif scope == "both":
        # Both: all INVENTORY + GAGA-coded pipeline (TO_ORDER, ORDERED)
        qs = (
            Shed.objects.filter(
                Q(status=Shed.Status.INVENTORY)
                | (
                    Q(status__in=[Shed.Status.TO_ORDER, Shed.Status.ORDERED])
                    & Q(customer_code__isnull=False)
                )
            )
            .annotate(customer_code_normalized=Upper(Trim("customer_code")))
            .filter(
                Q(status=Shed.Status.INVENTORY) | Q(customer_code_normalized="GAGA")
            )
        )
    else:
        # Inventory, sold, or other scopes: no filtering by customer code
        qs = Shed.objects.filter(status__in=statuses)

    if scope == "sold":
        if params.sold_year is not None:
            qs = qs.filter(pickup_date__year=params.sold_year)
        if params.sold_month is not None:
            qs = qs.filter(pickup_date__month=params.sold_month)

    # Optional: numeric sorting helpers for width/length if you ever need them later
    # (not required for your current default sort, but safe to keep around)
    qs = qs.annotate(
        width_i=Cast("width", IntegerField()),
        length_i=Cast("length", IntegerField()),
    )

    # Exact-match field filters (AND)
    for param_field, model_field in ALLOWED_FIELDS.items():
        value = getattr(params, param_field)
        if value is not None and value != "":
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

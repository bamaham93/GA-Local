# reports/querying/inventory_explorer.py
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

from django.db.models import IntegerField, Q, QuerySet
from django.db.models.functions import Cast, Trim, Upper
from inventory.models import Shed
from webtools.listing_prices import filter_by_website_price, parse_price_filter

SCOPE_TO_STATUSES = {
    "inventory": [Shed.Status.INVENTORY],  # inv
    "pipeline": [
        Shed.Status.TO_ORDER,
        Shed.Status.ORDERED,
    ],  # toord, ordd (excludes wl)
    "both": [Shed.Status.INVENTORY, Shed.Status.TO_ORDER, Shed.Status.ORDERED],
    "sold": [Shed.Status.SOLD],
}

GARAGE_STYLE_FILTER = "garages"
GARAGE_STYLE_VALUES = (
    Shed.Style.A_FRAME_GARAGE,
    Shed.Style.CAPE_COD_GARAGE,
    Shed.Style.DUTCH_BARN_GARAGE,
    Shed.Style.DOUBLE_WIDE_GARAGE,
    Shed.Style.CLASSIC_GARAGE,
)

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


ALLOWED_OPERATORS = {"eq", "gt", "lt"}
NUMERIC_OPERATOR_LOOKUP = {
    "eq": "",
    "gt": "__gt",
    "lt": "__lt",
}


@dataclass(frozen=True)
class ExplorerParams:
    scope: str = "inventory"
    serial_contains: str = ""
    customer_code_contains: str = ""
    note_contains: str = ""
    sold_year: Optional[int] = None
    sold_month: Optional[int] = None
    sold_year_op: str = "eq"
    sold_month_op: str = "eq"

    # field filters (width/length support eq/gt/lt; others exact-match)
    width: Optional[str] = None
    length: Optional[str] = None
    width_op: str = "eq"
    length_op: str = "eq"
    style: Optional[str] = None
    lp_smart_siding: Optional[bool] = None
    siding_color: Optional[str] = None
    trim_color: Optional[str] = None
    roofing_color: Optional[str] = None
    door_location: Optional[str] = None
    load_id: Optional[int] = None

    # website price range (sale price when on sale, otherwise retail)
    min_price: Optional[Decimal] = None
    max_price: Optional[Decimal] = None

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


def _clean_operator(op: str, default: str = "eq") -> str:
    op = (op or "").strip().lower()
    return op if op in ALLOWED_OPERATORS else default


def parse_params(get) -> ExplorerParams:
    scope = _clean_scope(get.get("scope", "inventory"))

    kwargs = {}
    for key in ALLOWED_FIELDS.keys():
        if key in {"lp_smart_siding", "width", "length"}:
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

    width = (get.get("width") or "").strip()
    length = (get.get("length") or "").strip()
    if _to_int(width, 1, 999) is None:
        width = ""
    if _to_int(length, 1, 999) is None:
        length = ""

    return ExplorerParams(
        scope=scope,
        serial_contains=(get.get("serial") or "").strip(),
        customer_code_contains=(get.get("customer_code") or "").strip(),
        note_contains=(get.get("notes") or "").strip(),
        sold_year=_to_int(get.get("year"), 1900, 9999),
        sold_month=_to_int(get.get("month"), 1, 12),
        sold_year_op=_clean_operator(get.get("year_op"), "eq"),
        sold_month_op=_clean_operator(get.get("month_op"), "eq"),
        width=width or None,
        length=length or None,
        width_op=_clean_operator(get.get("width_op"), "eq"),
        length_op=_clean_operator(get.get("length_op"), "eq"),
        lp_smart_siding=lp_smart_siding,
        load_id=_to_int(get.get("load"), 1),
        min_price=parse_price_filter(get.get("min_price")),
        max_price=parse_price_filter(get.get("max_price")),
        # ✅ multi-select friendly
        opt_all=_parse_int_values(get.getlist("opt_all")),
        opt_exclude=_parse_int_values(get.getlist("opt_exclude")),
        **kwargs,
    )


def build_queryset(params: ExplorerParams) -> QuerySet[Shed]:
    # Base: statuses per scope.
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
        year_lookup = {
            "eq": "pickup_date__year",
            "gt": "pickup_date__year__gt",
            "lt": "pickup_date__year__lt",
        }
        month_lookup = {
            "eq": "pickup_date__month",
            "gt": "pickup_date__month__gt",
            "lt": "pickup_date__month__lt",
        }
        if params.sold_year is not None:
            qs = qs.filter(**{year_lookup[params.sold_year_op]: params.sold_year})
        if params.sold_month is not None:
            qs = qs.filter(**{month_lookup[params.sold_month_op]: params.sold_month})

    # Optional: numeric sorting helpers for width/length if you ever need them later
    # (not required for your current default sort, but safe to keep around)
    qs = qs.annotate(
        width_i=Cast("width", IntegerField()),
        length_i=Cast("length", IntegerField()),
    )

    if params.width is not None:
        width_lookup = f"width_i{NUMERIC_OPERATOR_LOOKUP[params.width_op]}"
        try:
            width_value = int(params.width)
        except (TypeError, ValueError):
            width_value = None
        if width_value is not None:
            qs = qs.filter(**{width_lookup: width_value})

    if params.length is not None:
        length_lookup = f"length_i{NUMERIC_OPERATOR_LOOKUP[params.length_op]}"
        try:
            length_value = int(params.length)
        except (TypeError, ValueError):
            length_value = None
        if length_value is not None:
            qs = qs.filter(**{length_lookup: length_value})

    # Exact-match field filters (AND)
    for param_field, model_field in ALLOWED_FIELDS.items():
        if param_field in {"width", "length"}:
            continue
        value = getattr(params, param_field)
        if param_field == "style" and value == GARAGE_STYLE_FILTER:
            qs = qs.filter(style__in=GARAGE_STYLE_VALUES)
        elif value is not None and value != "":
            qs = qs.filter(**{model_field: value})

    if params.load_id is not None:
        qs = qs.filter(load_id=params.load_id)

    qs = filter_by_website_price(
        qs,
        minimum=params.min_price,
        maximum=params.max_price,
        regular_field="website_regular_price",
        sale_field="website_sale_price",
    )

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

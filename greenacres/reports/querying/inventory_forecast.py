# reports/querying/inventory_forecast.py
"""Projected stock-shed inventory from planned loads, assuming no sales.

Question answered: *if nothing else sells, how many stock sheds will we have on
a given day?*

The projection is supply only:

* **Day 0** is stock on hand: Inventory sheds whose customer code is blank or
  GAGA. Inventory held for a customer is reported separately, not counted.
* **Incoming** stock is Ordered GAGA sheds (and, behind a toggle, To Order GAGA
  sheds already on a load). Customer-order sheds are left out because
  ``receive_load()`` moves them straight to Sold.
* Each incoming shed lands on its **expected arrival date**: the load's
  ``received_date``, else the load's ``pickup_date`` plus the transit days
  setting, else the shed's own ``pickup_date``, else the PO shipping date.
  A shed with none of these is **Unscheduled** (listed, not plotted).
* An unreceived load whose expected date has passed counts as arriving today
  and is flagged **Overdue**.
* A shed split across loads (``ShedShipmentPart``) counts once, on the latest
  arrival among its parts, because it can't be sold until every part is here.
* A shed whose PO already shows a received quantity is excluded, as the stock
  planner does, and listed as "received on PO, not moved in CrossCut".

Nothing is stored. The forecast is rebuilt from live data on every call.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Optional

from django.conf import settings
from django.db.models import Q, Sum
from django.db.models.functions import Trim, Upper
from django.utils import timezone
from inventory.models import Shed
from reports.querying.inventory_explorer import (
    GARAGE_STYLE_FILTER,
    GARAGE_STYLE_VALUES,
)
from stores.models import Store

GAGA_CODE = "GAGA"
DEFAULT_WINDOW_DAYS = 90
WINDOW_PRESETS = (30, 60, 90, 180)
MAX_WINDOW_DAYS = 730

ARRIVAL_SCHEDULED = "scheduled"
ARRIVAL_OVERDUE = "overdue"
ARRIVAL_RECEIVED = "received"

DATE_SOURCE_RECEIVED = "load received date"
DATE_SOURCE_LOAD_PICKUP = "load pickup date"
DATE_SOURCE_SHED_PICKUP = "shed pickup date"
DATE_SOURCE_PO_SHIPPING = "PO shipping date"


def default_transit_days() -> int:
    """Days from pickup to arrival in Marietta, from settings (default 0)."""
    try:
        return max(int(getattr(settings, "INVENTORY_FORECAST_TRANSIT_DAYS", 0)), 0)
    except (TypeError, ValueError):
        return 0


def _width_sort_key(value) -> tuple:
    try:
        return (0, int(value))
    except (TypeError, ValueError):
        return (1, str(value))


@dataclass
class Arrival:
    """One load (or loose shed group) landing on one day."""

    load: Optional[object]
    expected_date: date
    status: str
    date_source: str
    planned_date: Optional[date] = None
    sheds: list = field(default_factory=list)
    running_total: int = 0

    @property
    def count(self) -> int:
        return len(self.sheds)

    @property
    def overdue(self) -> bool:
        return self.status == ARRIVAL_OVERDUE

    @property
    def label(self) -> str:
        if self.load is None:
            return "No load"
        return f"Load {self.load.load_number}"

    def by_width(self) -> dict:
        return dict(Counter(s.width for s in self.sheds))


@dataclass
class UnscheduledShed:
    shed: Shed
    reason: str


@dataclass
class InventoryForecast:
    store: Optional[Store]
    start: date
    end: date
    today: date
    include_to_order: bool
    transit_days: int
    width: Optional[str]
    style: Optional[str]
    on_hand: int
    on_hand_by_width: dict
    customer_held_count: int
    arrivals: list  # Arrival rows inside [start, end], in date order
    later_arrivals: list  # Arrival rows after end (outside the window)
    series: list  # [(date, total)] one point per day from start to end
    series_by_width: dict  # {width: [count per day]}
    unscheduled: list  # [UnscheduledShed]
    received_on_po: list  # [Shed]
    received_still_ordered: list  # [Shed] on a received load but still Ordered
    start_total: int
    end_total: int
    end_by_width: dict
    target: int

    @property
    def arriving_in_window(self) -> int:
        return sum(a.count for a in self.arrivals)

    @property
    def gap_to_target(self) -> int:
        """Projected total at the end of the window minus the target."""
        return self.end_total - self.target

    @property
    def widths(self) -> list:
        return sorted(self.series_by_width, key=_width_sort_key)


def _apply_filters(qs, width: Optional[str], style: Optional[str]):
    if width:
        qs = qs.filter(width=width)
    if style == GARAGE_STYLE_FILTER:
        qs = qs.filter(style__in=GARAGE_STYLE_VALUES)
    elif style:
        qs = qs.filter(style=style)
    return qs


def _base_qs(store: Optional[Store]):
    qs = Shed.objects.all()
    if store is not None:
        qs = qs.filter(store=store)
    return qs.annotate(code_norm=Upper(Trim("customer_code")))


def _stock_code_q() -> Q:
    return Q(code_norm__isnull=True) | Q(code_norm="") | Q(code_norm=GAGA_CODE)


def _load_for(shed: Shed):
    if shed.load_id:
        return shed.load
    container = shed.contained_in_shed
    if container is not None and container.load_id:
        return container.load
    return None


def _load_expectation(load, today: date, transit_days: int):
    """Return (expected_date, status, source) for a load, or None if undated."""
    if load.received_date:
        return load.received_date, ARRIVAL_RECEIVED, DATE_SOURCE_RECEIVED
    if load.pickup_date:
        expected = load.pickup_date + timedelta(days=transit_days)
        status = ARRIVAL_OVERDUE if expected < today else ARRIVAL_SCHEDULED
        return expected, status, DATE_SOURCE_LOAD_PICKUP
    return None


def _shed_fallback(shed: Shed, today: date, transit_days: int):
    """Dates from the shed itself when it has no dated load."""
    if shed.pickup_date:
        expected = shed.pickup_date + timedelta(days=transit_days)
        source = DATE_SOURCE_SHED_PICKUP
    else:
        link = getattr(shed, "po_shipping_link", None)
        if link is None or not link.shipping_date:
            return None
        expected = link.shipping_date + timedelta(days=transit_days)
        source = DATE_SOURCE_PO_SHIPPING
    status = ARRIVAL_OVERDUE if expected < today else ARRIVAL_SCHEDULED
    return expected, status, source


def _po_received(shed: Shed) -> bool:
    try:
        link = shed.po_shipping_link
    except Shed.po_shipping_link.RelatedObjectDoesNotExist:
        return False
    return bool(link.received_quantity and link.received_quantity > 0)


def _place_shed(shed: Shed, today: date, transit_days: int):
    """Decide where one incoming shed lands.

    Returns ``("arrival", load, expected, status, source)`` or
    ``("unscheduled", reason)``.
    """
    parts = list(shed.shipment_parts.all())
    if parts:
        # Split shed: sellable only once its last part lands, so every part
        # needs a dated load before the shed can be placed.
        best = None
        for part in parts:
            if not part.load_id:
                name = part.part_name or "A part"
                return ("unscheduled", f"{name} is not on a load yet")
            expectation = _load_expectation(part.load, today, transit_days)
            if expectation is None:
                return (
                    "unscheduled",
                    f"Part on Load {part.load.load_number} has no date",
                )
            if best is None or expectation[0] > best[1][0]:
                best = (part.load, expectation)
        load, (expected, status, source) = best
        return ("arrival", load, expected, status, source)

    load = _load_for(shed)
    if load is not None:
        expectation = _load_expectation(load, today, transit_days)
        if expectation is not None:
            return ("arrival", load, *expectation)

    fallback = _shed_fallback(shed, today, transit_days)
    if fallback is not None:
        return ("arrival", load, *fallback)

    if load is None:
        return ("unscheduled", "Not on a load")
    return ("unscheduled", f"Load {load.load_number} has no pickup date")


def resolve_target(store: Optional[Store]) -> int:
    if store is not None:
        return store.stock_shed_target or 0
    return (
        Store.objects.filter(active=True).aggregate(total=Sum("stock_shed_target"))[
            "total"
        ]
        or 0
    )


def build_inventory_forecast(
    store: Optional[Store],
    start: Optional[date] = None,
    end: Optional[date] = None,
    *,
    include_to_order: bool = False,
    width: Optional[str] = None,
    style: Optional[str] = None,
    transit_days: Optional[int] = None,
    today: Optional[date] = None,
) -> InventoryForecast:
    """Build the supply-only stock-shed projection for ``store``.

    ``store=None`` covers every store. ``start`` is clamped to today (there is
    no history in a forward projection) and ``end`` defaults to 90 days out.
    """
    today = today or timezone.localdate()
    start = max(start or today, today)
    end = end or (start + timedelta(days=DEFAULT_WINDOW_DAYS))
    if end < start:
        end = start
    if transit_days is None:
        transit_days = default_transit_days()
    transit_days = max(int(transit_days), 0)

    base = _apply_filters(_base_qs(store), width, style)

    # --- Day 0 --------------------------------------------------------------
    inventory_qs = base.filter(status=Shed.Status.INVENTORY)
    on_hand_widths = Counter(
        inventory_qs.filter(_stock_code_q()).values_list("width", flat=True)
    )
    on_hand = sum(on_hand_widths.values())
    customer_held_count = inventory_qs.exclude(_stock_code_q()).count()

    # --- Incoming -----------------------------------------------------------
    statuses = [Shed.Status.ORDERED]
    if include_to_order:
        statuses.append(Shed.Status.TO_ORDER)
    on_a_load = (
        Q(load__isnull=False)
        | Q(contained_in_shed__load__isnull=False)
        | Q(shipment_parts__load__isnull=False)
    )
    incoming_qs = (
        base.filter(status__in=statuses, code_norm=GAGA_CODE)
        # To Order sheds only count once they are on a load.
        .filter(Q(status=Shed.Status.ORDERED) | on_a_load)
        .distinct()
        .select_related("load", "contained_in_shed__load", "po_shipping_link")
        .prefetch_related("shipment_parts__load")
        .order_by("serial", "pk")
    )

    grouped: dict = {}
    unscheduled: list = []
    received_on_po: list = []
    received_still_ordered: list = []
    for shed in incoming_qs:
        if _po_received(shed):
            received_on_po.append(shed)
            continue
        placement = _place_shed(shed, today, transit_days)
        if placement[0] == "unscheduled":
            unscheduled.append(UnscheduledShed(shed=shed, reason=placement[1]))
            continue
        _, load, expected, status, source = placement
        if status == ARRIVAL_RECEIVED:
            received_still_ordered.append(shed)
        plotted = expected
        if status != ARRIVAL_SCHEDULED and expected < today:
            # Late or already-received loads still not in Inventory count today.
            plotted = today
        key = (load.pk if load is not None else None, plotted, status)
        if key not in grouped:
            grouped[key] = Arrival(
                load=load,
                expected_date=plotted,
                status=status,
                date_source=source,
                planned_date=expected,
            )
        grouped[key].sheds.append(shed)

    all_arrivals = sorted(
        grouped.values(),
        key=lambda a: (
            a.expected_date,
            a.load is None,
            getattr(a.load, "year", 0),
            getattr(a.load, "load_number", 0),
        ),
    )

    # --- Series -------------------------------------------------------------
    before_start = [a for a in all_arrivals if a.expected_date < start]
    in_window = [a for a in all_arrivals if start <= a.expected_date <= end]
    later = [a for a in all_arrivals if a.expected_date > end]

    widths = Counter(on_hand_widths)
    for arrival in before_start:
        widths.update(s.width for s in arrival.sheds)
    start_total = sum(widths.values())

    by_day = defaultdict(list)
    for arrival in in_window:
        by_day[arrival.expected_date].append(arrival)

    width_keys = set(widths)
    for arrival in in_window:
        width_keys.update(s.width for s in arrival.sheds)

    series = []
    series_by_width = {w: [] for w in width_keys}
    running = start_total
    day = start
    while day <= end:
        for arrival in by_day.get(day, ()):
            running += arrival.count
            arrival.running_total = running
            widths.update(s.width for s in arrival.sheds)
        series.append((day, running))
        for w in width_keys:
            series_by_width[w].append(widths.get(w, 0))
        day += timedelta(days=1)

    end_by_width = {
        w: widths[w] for w in sorted(widths, key=_width_sort_key) if widths[w]
    }

    return InventoryForecast(
        store=store,
        start=start,
        end=end,
        today=today,
        include_to_order=include_to_order,
        transit_days=transit_days,
        width=width or None,
        style=style or None,
        on_hand=on_hand,
        on_hand_by_width=dict(on_hand_widths),
        customer_held_count=customer_held_count,
        arrivals=in_window,
        later_arrivals=later,
        series=series,
        series_by_width=series_by_width,
        unscheduled=unscheduled,
        received_on_po=received_on_po,
        received_still_ordered=received_still_ordered,
        start_total=start_total,
        end_total=running,
        end_by_width=end_by_width,
        target=resolve_target(store),
    )


# ---------------------------------------------------------------------------
# Inline SVG step chart
# ---------------------------------------------------------------------------

CHART_WIDTH = 900
CHART_HEIGHT = 320
CHART_MARGIN = {"top": 24, "right": 24, "bottom": 40, "left": 48}
BAND_COLORS = (
    "#4b8b3b",
    "#2f6f9f",
    "#c98a1b",
    "#8a4f9e",
    "#b34a3c",
    "#3f8f8a",
    "#6c757d",
)


def _nice_max(value: int) -> int:
    if value <= 5:
        return 5
    for step in (5, 10, 20, 25, 50, 100, 200, 250, 500):
        if value <= step * 5:
            return ((value + step - 1) // step) * step
    return value


def build_step_chart(forecast: InventoryForecast, *, by_width: bool = False) -> dict:
    """Geometry for a server-rendered SVG step chart of ``forecast.series``."""
    m = CHART_MARGIN
    plot_w = CHART_WIDTH - m["left"] - m["right"]
    plot_h = CHART_HEIGHT - m["top"] - m["bottom"]
    values = [v for _, v in forecast.series] or [forecast.start_total]
    days = max(len(forecast.series) - 1, 1)
    y_max = _nice_max(max(max(values), forecast.target, 1))

    def x(i: int) -> float:
        return round(m["left"] + plot_w * i / days, 1)

    def y(v: float) -> float:
        return round(m["top"] + plot_h - plot_h * v / y_max, 1)

    def step_points(counts: list) -> list:
        points = [(x(0), y(counts[0]))]
        for i in range(1, len(counts)):
            if counts[i] != counts[i - 1]:
                points.append((x(i), y(counts[i - 1])))
                points.append((x(i), y(counts[i])))
        points.append((x(len(counts) - 1), y(counts[-1])))
        return points

    def path(points: list) -> str:
        return "M" + " L".join(f"{px},{py}" for px, py in points)

    line_path = path(step_points(values)) if forecast.series else ""

    bands = []
    if by_width and forecast.series:
        lower = [0] * len(forecast.series)
        for idx, w in enumerate(forecast.widths):
            counts = forecast.series_by_width[w]
            if not any(counts):
                continue
            upper = [lo + c for lo, c in zip(lower, counts)]
            top = step_points(upper)
            bottom = list(reversed(step_points(lower)))
            bands.append(
                {
                    "width": w,
                    "color": BAND_COLORS[idx % len(BAND_COLORS)],
                    "path": path(top + bottom) + " Z",
                    "end": counts[-1],
                }
            )
            lower = upper

    index = {d: i for i, (d, _) in enumerate(forecast.series)}
    steps = []
    for arrival in forecast.arrivals:
        i = index.get(arrival.expected_date)
        if i is None:
            continue
        steps.append(
            {
                "x": x(i),
                "y": y(arrival.running_total),
                "label": (
                    str(arrival.load.load_number) if arrival.load is not None else "—"
                ),
                "count": arrival.count,
                "overdue": arrival.overdue,
                "title": f"{arrival.label}: +{arrival.count} on {arrival.expected_date:%b %d}",
            }
        )

    y_ticks = [{"y": y(v), "value": v} for v in range(0, y_max + 1, max(y_max // 5, 1))]
    x_ticks = []
    if forecast.series:
        count = min(6, len(forecast.series))
        seen = set()
        for k in range(count):
            i = round(days * k / max(count - 1, 1))
            if i in seen:
                continue
            seen.add(i)
            x_ticks.append(
                {"x": x(i), "label": forecast.series[i][0].strftime("%b %d")}
            )

    return {
        "width": CHART_WIDTH,
        "height": CHART_HEIGHT,
        "plot_left": m["left"],
        "plot_right": CHART_WIDTH - m["right"],
        "plot_top": m["top"],
        "plot_bottom": m["top"] + plot_h,
        "line_path": line_path,
        "bands": bands,
        "steps": steps,
        "target_y": y(forecast.target) if forecast.target else None,
        "target": forecast.target,
        "y_ticks": y_ticks,
        "x_ticks": x_ticks,
    }

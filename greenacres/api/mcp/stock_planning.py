"""Stock-shed ordering recommendations.

Question answered: *which stock sheds should we order next, and how many?*

Definitions (all taken from how CrossCut already works):

* **Stock shed** - a shed coded to customer code ``GAGA``. Receiving a GAGA
  shed puts it in Inventory; any other code goes straight to Sold.
* **Model** - style + width + length + siding (painted/vinyl) + Deluxe (NED).
  Colors are reported as a secondary hint, not part of the key, so a couple
  of unsold colors don't split the demand signal.
* **Stock sale** - a shed sold from stock: its ``sale_type`` is Stock when set,
  otherwise it moved Inventory -> Sold in the status log.
* **Customer order** - a non-GAGA shed ordered inside the window. It does not
  draw down stock, but shows what customers want, so it counts at a reduced
  weight toward demand.
* **Supply** - stock on hand (Inventory) + stock on order (Ordered) + stock
  planned (To Order). Wish List sheds are ideas, not supply, and are only
  reported.

Everything is deterministic and explained in the output so the assistant can
show its work.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from datetime import timedelta
from types import SimpleNamespace

from django.db.models import F, OuterRef, Q, Subquery, Sum
from django.db.models.functions import Trim, Upper
from django.utils import timezone
from inventory.models import Shed, ShedStatusLog
from leadtime.models import Manufacturer
from stores.models import Store

from .recent_work import AGED_INVENTORY_DAYS, GAGA_CODE, HAS_SALE_TYPE, sale_kind

DAYS_PER_MONTH = 30.4375
RECENT_SALES_DAYS = 60


def _width_key(value: str):
    try:
        return (0, int(value))
    except (TypeError, ValueError):
        return (1, str(value))


def _model_key(style, width, length, painted, ned) -> tuple:
    return (style, str(width), str(length), bool(painted), bool(ned))


def _model_code(key: tuple) -> str:
    style, width, length, painted, ned = key
    # display_abbreviation only reads ``self.style``, so a stand-in is enough
    # and keeps the abbreviations defined in exactly one place (the model).
    abbr = Shed.display_abbreviation(SimpleNamespace(style=style))
    return f"S{'P' if painted else 'V'}{'NED' if ned else ''}{abbr}{width}{length}"


def _model_label(key: tuple) -> str:
    style, width, length, painted, ned = key
    style_label = dict(Shed.Style.choices).get(style, style)
    deluxe = "Deluxe " if ned else ""
    siding = "painted" if painted else "vinyl"
    return f"{width}x{length} {deluxe}{style_label} ({siding})"


def _top_colors(rows: list[dict], field: str, choices: dict, n: int = 3) -> list[dict]:
    counts = Counter(r[field] for r in rows if r.get(field))
    return [
        {"color": str(choices.get(code, code)).strip(), "count": count}
        for code, count in counts.most_common(n)
    ]


def recommend_stock_orders(
    lookback_days: int,
    cover_months: float,
    customer_order_weight: float,
    min_evidence: int,
    limit: int,
) -> dict:
    now = timezone.now()
    today = timezone.localdate()
    since_dt = now - timedelta(days=lookback_days)
    since_date = today - timedelta(days=lookback_days)
    recent_dt = now - timedelta(days=RECENT_SALES_DAYS)
    months = lookback_days / DAYS_PER_MONTH

    color_choices = dict(Shed.Color.choices)
    roof_choices = dict(Shed.RoofingColor.choices)

    fields = ("style", "width", "length", "siding_painted", "NED")
    color_fields = ("siding_color", "trim_color", "roofing_color")

    code_norm = Upper(Trim("customer_code"))

    # --- Supply -------------------------------------------------------------
    entered_inventory = ShedStatusLog.objects.filter(
        shed=OuterRef("pk"), new_status=Shed.Status.INVENTORY
    ).order_by("-timestamp")

    on_hand_rows = list(
        Shed.objects.filter(status=Shed.Status.INVENTORY)
        # Inventory held for a specific customer is not free stock.
        .annotate(code_norm=code_norm)
        .filter(Q(code_norm__isnull=True) | Q(code_norm="") | Q(code_norm=GAGA_CODE))
        .annotate(entered_at=Subquery(entered_inventory.values("timestamp")[:1]))
        .values(*fields, "entered_at")
    )
    pipeline_rows = list(
        Shed.objects.filter(status__in=[Shed.Status.TO_ORDER, Shed.Status.ORDERED])
        .annotate(code_norm=code_norm)
        .filter(code_norm=GAGA_CODE)
        # Already received on the PO, just not moved in CrossCut yet.
        .exclude(po_shipping_link__received_quantity__gt=0)
        .values(*fields, "status")
    )
    wishlist_rows = list(
        Shed.objects.filter(status=Shed.Status.WISH_LIST)
        .annotate(code_norm=code_norm)
        .filter(code_norm=GAGA_CODE)
        .values(*fields)
    )

    # --- Demand -------------------------------------------------------------
    extra = {"sale_type": F("shed__sale_type")} if HAS_SALE_TYPE else {}
    sale_logs = (
        ShedStatusLog.objects.filter(
            new_status=Shed.Status.SOLD, timestamp__gte=since_dt
        )
        .order_by("timestamp")
        .values(
            "shed_id",
            "timestamp",
            "old_status",
            **extra,
            **{f: F(f"shed__{f}") for f in fields},
            **{f: F(f"shed__{f}") for f in color_fields},
        )
    )
    stock_sales: dict[int, dict] = {}
    for row in sale_logs:
        kind = sale_kind(row.get("sale_type"), row["old_status"])
        if kind == "stock_sale":
            stock_sales[row["shed_id"]] = row  # one sale per shed (latest wins)
        else:
            stock_sales.pop(row["shed_id"], None)

    customer_rows = list(
        Shed.objects.exclude(status=Shed.Status.WISH_LIST)
        .annotate(code_norm=code_norm)
        .exclude(code_norm=GAGA_CODE)
        .exclude(code_norm__isnull=True)
        .exclude(code_norm="")
        .filter(order_date__gte=since_date)
        .values(*fields, *color_fields)
    )

    # --- Group by model -----------------------------------------------------
    def key_of(row):
        return _model_key(*(row[f] for f in fields))

    models: dict[tuple, dict] = defaultdict(
        lambda: {
            "on_hand": 0,
            "ordered": 0,
            "to_order": 0,
            "wishlist": 0,
            "aged_on_hand": 0,
            "oldest_on_hand_days": None,
            "stock_sales": [],
            "customer_orders": [],
        }
    )
    for row in on_hand_rows:
        bucket = models[key_of(row)]
        bucket["on_hand"] += 1
        if row["entered_at"]:
            age = (now - row["entered_at"]).days
            if (
                bucket["oldest_on_hand_days"] is None
                or age > bucket["oldest_on_hand_days"]
            ):
                bucket["oldest_on_hand_days"] = age
            if age >= AGED_INVENTORY_DAYS:
                bucket["aged_on_hand"] += 1
    for row in pipeline_rows:
        bucket = models[key_of(row)]
        bucket["ordered" if row["status"] == Shed.Status.ORDERED else "to_order"] += 1
    for row in wishlist_rows:
        models[key_of(row)]["wishlist"] += 1
    for row in stock_sales.values():
        models[key_of(row)]["stock_sales"].append(row)
    for row in customer_rows:
        models[key_of(row)]["customer_orders"].append(row)

    # --- Score each model ---------------------------------------------------
    order, watch, overstocked, no_demand = [], [], [], []
    for key, b in models.items():
        sales = len(b["stock_sales"])
        cust = len(b["customer_orders"])
        evidence = sales + cust
        weighted = sales + customer_order_weight * cust
        rate = weighted / months  # weighted units per month
        supply = b["on_hand"] + b["ordered"] + b["to_order"]
        wanted = rate * cover_months  # exact demand over the cover period
        # Whole sheds only: round to nearest so a 0.03 shortfall isn't a shed.
        target = math.floor(wanted + 0.5)
        # Anything that has actually sold should keep at least one in stock.
        if evidence >= min_evidence:
            target = max(target, 1)
        suggested = max(0, target - supply)

        recent_sales = sum(1 for r in b["stock_sales"] if r["timestamp"] >= recent_dt)
        colors_src = b["stock_sales"] + b["customer_orders"]
        entry = {
            "model": _model_label(key),
            "invoice_code": _model_code(key),
            "demand": {
                "stock_sales": sales,
                f"stock_sales_last_{RECENT_SALES_DAYS}_days": recent_sales,
                "customer_orders": cust,
                "weighted_units_per_month": round(rate, 2),
            },
            "supply": {
                "on_hand": b["on_hand"],
                "ordered": b["ordered"],
                "to_order": b["to_order"],
                "total": supply,
                "on_wish_list": b["wishlist"],
            },
            "months_of_cover": round(supply / rate, 1) if rate > 0 else None,
            "target_stock": target,
            "demand_over_cover_period": round(wanted, 2),
            "suggested_order_qty": suggested,
            "confidence": (
                "high" if evidence >= 5 else "medium" if evidence >= 3 else "low"
            ),
            "popular_colors": {
                "siding": _top_colors(colors_src, "siding_color", color_choices),
                "trim": _top_colors(colors_src, "trim_color", color_choices),
                "roofing": _top_colors(colors_src, "roofing_color", roof_choices),
            },
        }

        if evidence == 0:
            if supply > 0:
                no_demand.append(
                    {
                        **entry,
                        "reason": (
                            f"No stock sales or customer orders in {lookback_days} days, "
                            f"yet {supply} on hand/on order."
                        ),
                        "oldest_on_hand_days": b["oldest_on_hand_days"],
                    }
                )
            continue

        if suggested > 0 and evidence >= min_evidence:
            entry["reason"] = _order_reason(
                sales, cust, rate, supply, target, cover_months
            )
            entry["_sort"] = (b["on_hand"] > 0, supply / rate if rate else 0, -weighted)
            order.append(entry)
        elif suggested > 0:
            entry["reason"] = (
                f"Only {evidence} sale/order(s) so far (need {min_evidence} to recommend) "
                f"and nothing in stock or on order."
            )
            watch.append(entry)
        elif supply > max(2 * target, target + 2):
            excess = supply - target
            entry["reason"] = (
                f"{supply} on hand/on order against a {cover_months:g}-month need of "
                f"{target}; roughly {excess} more than needed."
            )
            entry["excess_units"] = excess
            entry["aged_on_hand"] = b["aged_on_hand"]
            overstocked.append(entry)

    order.sort(key=lambda e: e.pop("_sort"))
    overstocked.sort(key=lambda e: -e["excess_units"])
    watch.sort(key=lambda e: -e["demand"]["weighted_units_per_month"])
    no_demand.sort(key=lambda e: -e["supply"]["total"])

    # --- Context ------------------------------------------------------------
    total_on_hand = len(on_hand_rows)
    total_pipeline = len(pipeline_rows)
    total_suggested = sum(e["suggested_order_qty"] for e in order)
    target_total = (
        Store.objects.filter(active=True).aggregate(total=Sum("stock_shed_target"))[
            "total"
        ]
        or 0
    )
    totals = {
        "stock_on_hand": total_on_hand,
        "stock_on_order": total_pipeline,
        "stock_sales_in_window": len(stock_sales),
        "customer_orders_in_window": len(customer_rows),
        "suggested_order_total": total_suggested,
        "store_stock_shed_target": target_total or None,
        "stock_after_suggested_orders": total_on_hand
        + total_pipeline
        + total_suggested,
    }

    notes = [
        "Stock sales come from the shed status log (Inventory -> Sold); sales made "
        "before status logging existed are not counted.",
        "Customer orders are non-GAGA sheds with an order date in the window; they "
        f"count at {customer_order_weight:g}x because they don't draw down stock.",
        "Seasonality is not modelled. Compare a longer lookback with a shorter one "
        "if the season is changing.",
    ]
    if target_total and totals["stock_after_suggested_orders"] > target_total:
        notes.append(
            f"Following every suggestion would put stock at "
            f"{totals['stock_after_suggested_orders']}, above the stores' combined "
            f"target of {target_total}; consider trimming the lowest-confidence lines."
        )

    return {
        "as_of": today.isoformat(),
        "assumptions": {
            "lookback_days": lookback_days,
            "cover_months": cover_months,
            "customer_order_weight": customer_order_weight,
            "min_evidence": min_evidence,
            "stock_shed_definition": "customer code GAGA",
        },
        "totals": totals,
        "order_these": order[:limit],
        "watch": watch[:limit],
        "overstocked": overstocked[:limit],
        "no_recent_demand": no_demand[:limit],
        "vendors": _vendor_schedule(today),
        "notes": notes,
    }


def _order_reason(sales, cust, rate, supply, target, cover_months) -> str:
    parts = []
    if sales:
        parts.append(f"{sales} stock sale(s)")
    if cust:
        parts.append(f"{cust} customer order(s)")
    return (
        f"{' and '.join(parts)} in the window (~{rate:.1f}/month). "
        f"Want about {target} on hand for {cover_months:g} months of cover; "
        f"have {supply} on hand or on order."
    )


def _vendor_schedule(today) -> list[dict]:
    """Next known order dates for active shed vendors, as planning context."""
    vendors = Manufacturer.objects.filter(
        active=True, category=Manufacturer.Category.SHEDS
    ).order_by("name")
    return [
        {
            "vendor": v.name,
            "next_order_date": (
                v.next_order_date.isoformat() if v.next_order_date else None
            ),
            "order_interval": (
                f"{v.order_interval_amount} {v.order_interval_unit}"
                if v.order_interval_amount
                else None
            ),
            "shipping_days": v.shipping_days,
        }
        for v in vendors
    ]

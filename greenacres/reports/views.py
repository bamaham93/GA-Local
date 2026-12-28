# file: reports/views.py

from datetime import date, timedelta
from io import BytesIO

from django.contrib.auth.decorators import login_required
from django.db.models import Count, IntegerField, OuterRef, Subquery, Sum
from django.db.models.functions import Cast, Trim, Upper
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from inventory.inventory_report import InventoryReport
from inventory.models import Shed, ShedOption, ShedStatusLog
from inventory.shed_colors import color_swatch, saved_shades
from reports.querying.inventory_explorer import (
    GARAGE_STYLE_FILTER,
    GARAGE_STYLE_VALUES,
    build_queryset,
    parse_params,
)
from reports.querying.inventory_forecast import (
    DEFAULT_WINDOW_DAYS,
    MAX_WINDOW_DAYS,
    WINDOW_PRESETS,
    build_inventory_forecast,
    build_step_chart,
)
from reports.shed_signs import generate_shed_signs_pdf
from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from stores.models import Store


def _to_int(value, min_value=None, max_value=None):
    """Return int(value) or None if invalid/out of range."""
    try:
        n = int(value)
    except (TypeError, ValueError):
        return None
    if min_value is not None and n < min_value:
        return None
    if max_value is not None and n > max_value:
        return None
    return n


class NumberedCanvas(canvas.Canvas):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        super().showPage()

    def save(self):
        # Add page numbers to each page
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_page_number(num_pages)
            super().showPage()
        super().save()

    def draw_page_number(self, page_count):
        self.setFont("Helvetica", 9)
        self.drawRightString(
            200 * mm, 15 * mm, f"Page {self._pageNumber} of {page_count}"
        )


def sold_shed_report(request):
    query = request.GET.copy()
    query["scope"] = "sold"
    url = f"/reports/explorer/?{query.urlencode()}"
    return redirect(url)


# def inventory_report(request):
#     """Printable inventory report (HTML)."""
#     sheds = (
#         Shed.objects.filter(status="inv")
#         .annotate(
#             width_i=Cast("width", IntegerField()),
#             length_i=Cast("length", IntegerField()),
#         )
#         .order_by("-width_i", "-length_i", "style")
#     )
#     return render(request, "reports/inventory_report.html", {"sheds": sheds})


def inventory_report_pdf(request):
    """
    Inventory PDF with a 'Style' column.
    - ?style=full (default) shows full text via get_style_display()
    - ?style=abbr shows model's display_abbreviation()
    """
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter)

    sheds = (
        Shed.objects.filter(status="inv")
        .annotate(
            width_i=Cast("width", IntegerField()),
            length_i=Cast("length", IntegerField()),
        )
        .order_by("-width_i", "-length_i", "style")
    )
    shed_count = sheds.count()

    styles = getSampleStyleSheet()
    story = []

    # Title
    story.append(Paragraph("Inventory Report", styles["Title"]))

    # Subtitle: timestamp + shed count
    timestamp = timezone.localtime().strftime("%Y-%m-%d %H:%M")
    subtitle_text = f"Generated {timestamp} — Total Sheds in Inventory: {shed_count}"
    story.append(Paragraph(subtitle_text, styles["Normal"]))

    # spacing
    story.append(Paragraph("<br/><br/>", styles["Normal"]))

    # Style format toggle
    style_format = (request.GET.get("style", "full") or "full").lower()

    # Table header and rows
    data = [
        [
            "Serial",
            "Style",
            "Width",
            "Length",
            "Siding Color",
            "Trim Color",
            "Door Location",
        ]
    ]
    for shed in sheds:
        if style_format == "abbr":
            style_value = shed.display_abbreviation()
        else:
            get_style_display = getattr(shed, "get_style_display", None)
            style_value = (
                get_style_display()
                if callable(get_style_display)
                else (shed.style or "")
            )

        data.append(
            [
                shed.serial,
                style_value,
                shed.get_width_display(),
                shed.get_length_display(),
                shed.get_siding_color_display(),
                shed.get_trim_color_display(),
                shed.get_door_location_display() if shed.door_location else "",
            ]
        )

    table = Table(data, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.grey),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 10),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 8),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.black),
                (
                    "ROWBACKGROUNDS",
                    (0, 1),
                    (-1, -1),
                    [colors.whitesmoke, colors.lightgrey],
                ),
            ]
        )
    )

    story.append(table)

    # page number
    def draw_page_number(c, _doc):
        c.setFont("Helvetica", 9)
        c.drawRightString(200 * mm, 15 * mm, f"Page {c.getPageNumber()}")

    doc.build(story, onLaterPages=draw_page_number, onFirstPage=draw_page_number)
    buffer.seek(0)
    return HttpResponse(buffer, content_type="application/pdf")


def inventory_report(request):
    sheds = (
        Shed.objects.filter(status=Shed.Status.INVENTORY)
        .annotate(
            width_i=Cast("width", IntegerField()),
            length_i=Cast("length", IntegerField()),
        )
        .order_by("-width_i", "-length_i", "style")
    )
    report = InventoryReport(sheds)
    buffer = report.generate()

    response = HttpResponse(buffer, content_type="application/pdf")
    response["Content-Disposition"] = "inline; filename=inventory_report.pdf"
    return response


@login_required
def inventory_explorer(request):
    context = {
        "options": ShedOption.objects.all(),
        "scope_choices": [
            ("inventory", "Inventory"),
            ("pipeline", "Pipeline"),
            ("both", "Both"),
            ("sold", "Sold"),
        ],
        "width_choices": Shed.Width.choices,
        "length_choices": Shed.Length.choices,
        "style_choices": [(GARAGE_STYLE_FILTER, "All Garages"), *Shed.Style.choices],
        "color_choices": Shed.Color.choices,
        "roof_choices": Shed.RoofingColor.choices,
        "door_location_choices": Shed.DoorLocation.choices,
    }
    return render(request, "reports/inventory_explorer.html", context)


def _price_or_none(value):
    """JSON-friendly price: a number with cents, or ``None``."""
    return float(value) if value is not None else None


@login_required
def inventory_explorer_data(request):
    """Return all explorer-eligible sheds as JSON for client-side filtering."""
    qs = (
        Shed.objects.filter(
            status__in=[
                Shed.Status.INVENTORY,
                Shed.Status.TO_ORDER,
                Shed.Status.ORDERED,
                Shed.Status.SOLD,
            ]
        )
        .select_related("load", "designer_creation")
        .prefetch_related("option_links")
        .annotate(
            sold_at=Subquery(
                ShedStatusLog.objects.filter(
                    shed_id=OuterRef("pk"),
                    new_status=Shed.Status.SOLD,
                )
                .order_by("-timestamp")
                .values("timestamp")[:1]
            )
        )
    )

    shades = saved_shades()
    sheds = []
    for shed in qs:
        sheds.append(
            {
                "serial": shed.serial or "",
                "customer_code": shed.customer_code or "",
                "status": shed.status,
                "status_display": shed.get_status_display(),
                "width": shed.width or "",
                "length": shed.length or "",
                "style": shed.style or "",
                "style_display": shed.get_style_display(),
                "is_garage": shed.style in GARAGE_STYLE_VALUES,
                "siding_color": shed.siding_color or "",
                "siding_color_display": shed.get_siding_color_display(),
                "lp_smart_siding": shed.lp_smart_siding,
                "trim_color": shed.trim_color or "",
                "trim_color_display": shed.get_trim_color_display(),
                "roofing_color": shed.roofing_color or "",
                "roofing_color_display": shed.get_roofing_color_display(),
                "swatches": {
                    part: color_swatch(shed, part, shades)
                    for part in ("siding", "trim", "roof")
                },
                "door_location": shed.door_location or "",
                "door_location_display": shed.get_door_location_display() or "",
                "notes": shed.notes or "",
                "website_url": shed.website_url or "",
                "website_regular_price": _price_or_none(shed.website_regular_price),
                "website_sale_price": _price_or_none(shed.website_sale_price),
                "website_price": _price_or_none(shed.website_price),
                "pickup_date": (
                    shed.pickup_date.isoformat() if shed.pickup_date else None
                ),
                "sold_date": (
                    timezone.localdate(shed.sold_at).isoformat()
                    if shed.sold_at
                    else None
                ),
                "pickup_year": (
                    shed.pickup_date.year if shed.pickup_date else None
                ),
                "pickup_month": (
                    shed.pickup_date.month if shed.pickup_date else None
                ),
                "load_number": shed.load.load_number if shed.load else None,
                "option_ids": [
                    link.option_id for link in shed.option_links.all()
                ],
                "is_gaga": (shed.customer_code or "").strip().upper() == "GAGA",
            }
        )

    return JsonResponse({"sheds": sheds})


@login_required
def shed_signs_pdf(request):
    params = parse_params(request.GET)
    sheds = build_queryset(params).order_by("style", "-length_i", "-width_i", "serial")
    buffer = generate_shed_signs_pdf(sheds)

    response = HttpResponse(buffer, content_type="application/pdf")
    response["Content-Disposition"] = 'inline; filename="shed_signs.pdf"'
    return response


def _pipeline_qs():
    """Return the queryset of GAGA-coded stock sheds on order (pipeline)."""
    return (
        Shed.objects.filter(status__in=[Shed.Status.TO_ORDER, Shed.Status.ORDERED])
        .annotate(customer_code_normalized=Upper(Trim("customer_code")))
        .filter(customer_code_normalized="GAGA")
    )


def _parse_iso_date(value):
    try:
        return date.fromisoformat(str(value).strip())
    except (TypeError, ValueError):
        return None


def _forecast_params(request):
    """Validate the Inventory Forecast filters, falling back to defaults."""
    from stores.helpers import get_default_store

    today = timezone.localdate()
    get = request.GET

    store_param = (get.get("store") or "").strip()
    if store_param == "all":
        store = None
    elif store_param:
        store = Store.objects.filter(pk=_to_int(store_param, min_value=1)).first()
        if store is None:
            store = get_default_store(request.user)
    else:
        store = get_default_store(request.user)

    end = _parse_iso_date(get.get("end"))
    days = _to_int(get.get("days"), min_value=1, max_value=MAX_WINDOW_DAYS)
    if end is not None and today <= end <= today + timedelta(days=MAX_WINDOW_DAYS):
        days = (end - today).days
    else:
        end = None
        days = days or DEFAULT_WINDOW_DAYS
        end = today + timedelta(days=days)

    width = (get.get("width") or "").strip()
    if width not in Shed.Width.values:
        width = ""
    style = (get.get("style") or "").strip()
    if style != GARAGE_STYLE_FILTER and style not in Shed.Style.values:
        style = ""

    group = "width" if get.get("group") == "width" else "total"
    include_to_order = (get.get("to_order") or "").lower() in {"1", "on", "true"}
    return {
        "store": store,
        "today": today,
        "end": end,
        "days": days,
        "width": width,
        "style": style,
        "group": group,
        "include_to_order": include_to_order,
    }


@login_required
def inventory_forecast(request):
    """Projected stock sheds from planned loads, assuming nothing else sells."""
    params = _forecast_params(request)
    forecast = build_inventory_forecast(
        params["store"],
        params["today"],
        params["end"],
        include_to_order=params["include_to_order"],
        width=params["width"] or None,
        style=params["style"] or None,
        today=params["today"],
    )
    context = {
        "forecast": forecast,
        "chart": build_step_chart(forecast, by_width=params["group"] == "width"),
        "params": params,
        "window_presets": WINDOW_PRESETS,
        "stores": Store.objects.filter(active=True).order_by("name"),
        "width_choices": Shed.Width.choices,
        "style_choices": [(GARAGE_STYLE_FILTER, "All Garages"), *Shed.Style.choices],
        "filtered": bool(params["width"] or params["style"]),
        "width_rows": [
            {
                "width": w,
                "today": forecast.on_hand_by_width.get(w, 0),
                "end": count,
            }
            for w, count in forecast.end_by_width.items()
        ],
        "title": "Inventory Forecast",
    }
    return render(request, "reports/inventory_forecast.html", context)


@login_required
def executive_report(request):
    """Executive dashboard: inventory snapshot + width breakdown."""
    return render(request, "reports/executive_report.html", _executive_report_context())


def _executive_report_context():
    """Build the shared data snapshot for the Executive Report HTML and PDF."""
    inv_qs = Shed.objects.filter(status=Shed.Status.INVENTORY)
    pipeline_qs = _pipeline_qs()

    inv_count = inv_qs.count()
    pipeline_count = pipeline_qs.count()
    total = inv_count + pipeline_count
    stock_shed_target = (
        Store.objects.filter(active=True).aggregate(total=Sum("stock_shed_target"))[
            "total"
        ]
        or 0
    )
    stock_shed_gap = max(stock_shed_target - inv_count, 0)
    stock_shed_gap_after_pipeline = total - stock_shed_target

    # Sheds sold in the last 30 days (by when they transitioned to SOLD status)
    cutoff = timezone.localdate() - timedelta(days=30)
    recent_sold_ids = (
        ShedStatusLog.objects.filter(
            new_status=Shed.Status.SOLD,
            timestamp__date__gte=cutoff,
        )
        .values_list("shed_id", flat=True)
        .distinct()
    )
    sold_qs = Shed.objects.filter(id__in=recent_sold_ids)
    sold_last_month_count = sold_qs.count()
    sale_type_counts = {
        row["sale_type"]: row["count"]
        for row in sold_qs.values("sale_type").annotate(count=Count("id"))
    }
    stock_sale_count = sale_type_counts.get(Shed.SaleType.STOCK, 0)
    customer_order_count = sale_type_counts.get(Shed.SaleType.CUSTOMER_ORDER, 0)
    unknown_sale_count = sold_last_month_count - stock_sale_count - customer_order_count

    # Per-width counts — ordered numerically by width value
    inv_by_width = {
        row["width"]: row["count"]
        for row in inv_qs.values("width").annotate(count=Count("id"))
    }
    pipeline_by_width = {
        row["width"]: row["count"]
        for row in pipeline_qs.values("width").annotate(count=Count("id"))
    }
    sold_by_width = {
        row["width"]: row["count"]
        for row in sold_qs.values("width").annotate(count=Count("id"))
    }

    # Build rows for every width that appears in either set, sorted numerically
    def _width_sort_key(w):
        try:
            return int(w)
        except (TypeError, ValueError):
            return 0

    def _calc_months_of_supply(total_units, sold_units):
        if not sold_units:
            return None
        return round(total_units / sold_units, 1)

    current_widths = sorted(set(inv_by_width) | set(pipeline_by_width), key=_width_sort_key)
    all_widths = sorted(
        set(inv_by_width) | set(pipeline_by_width) | set(sold_by_width),
        key=_width_sort_key,
    )

    width_rows = []
    for w in current_widths:
        inv_n = inv_by_width.get(w, 0)
        pipe_n = pipeline_by_width.get(w, 0)
        width_rows.append(
            {
                "label": f"{w}'",
                "inv": inv_n,
                "pipeline": pipe_n,
                "total": inv_n + pipe_n,
            }
        )

    sold_width_rows = [
        {"label": f"{w}'", "count": sold_by_width[w]}
        for w in sorted(sold_by_width, key=_width_sort_key)
    ]
    max_total = max((row["total"] for row in width_rows), default=0)
    max_sold = max(sold_by_width.values(), default=0)

    inventory_chart_rows = []
    for row in width_rows:
        row_total = row["total"]
        inventory_chart_rows.append(
            {
                **row,
                "bar_pct": (row_total / max_total * 100) if max_total else 0,
                "inv_pct": (row["inv"] / row_total * 100) if row_total else 0,
                "pipeline_pct": (row["pipeline"] / row_total * 100)
                if row_total
                else 0,
            }
        )

    sales_chart_rows = []
    months_of_supply_rows = []
    for w in all_widths:
        inv_n = inv_by_width.get(w, 0)
        pipe_n = pipeline_by_width.get(w, 0)
        total_n = inv_n + pipe_n
        sold_n = sold_by_width.get(w, 0)
        months_of_supply = _calc_months_of_supply(total_n, sold_n)
        row = {
            "label": f"{w}'",
            "inv": inv_n,
            "pipeline": pipe_n,
            "total": total_n,
            "sold": sold_n,
            "months_of_supply": months_of_supply,
        }
        sales_chart_rows.append(
            {
                **row,
                "bar_pct": (sold_n / max_sold * 100) if max_sold else 0,
            }
        )
        months_of_supply_rows.append(row)

    context = {
        "title": "Executive Report",
        "inv_count": inv_count,
        "pipeline_count": pipeline_count,
        "total": total,
        "stock_shed_target": stock_shed_target,
        "stock_shed_gap": stock_shed_gap,
        "stock_shed_gap_after_pipeline": stock_shed_gap_after_pipeline,
        "width_rows": width_rows,
        "inventory_chart_rows": inventory_chart_rows,
        "sold_last_month_count": sold_last_month_count,
        "stock_sale_count": stock_sale_count,
        "customer_order_count": customer_order_count,
        "unknown_sale_count": unknown_sale_count,
        "sold_last_month_width_rows": sold_width_rows,
        "sales_chart_rows": sales_chart_rows,
        "months_of_supply_rows": months_of_supply_rows,
    }
    return context


def _format_after_pipeline(value):
    if value > 0:
        return f"+{value} above target"
    if value < 0:
        return f"{abs(value)} below target"
    return "On target"


def _section_title(text, styles):
    return Paragraph(f"<b>{text}</b>", styles["Heading3"])


def _table(data, widths=None):
    table = Table(data, colWidths=widths, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#4b8b3b")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 9),
                ("FONTSIZE", (0, 1), (-1, -1), 8),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 6),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cccccc")),
                (
                    "ROWBACKGROUNDS",
                    (0, 1),
                    (-1, -1),
                    [colors.white, colors.HexColor("#f4f6f3")],
                ),
            ]
        )
    )
    return table


@login_required
def executive_report_pdf(request):
    """Downloadable Executive Report snapshot for offline presentation."""
    context = _executive_report_context()
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(letter),
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
    )

    styles = getSampleStyleSheet()
    story = [
        Paragraph("Executive Report", styles["Title"]),
        Paragraph(
            f"Generated {timezone.localtime().strftime('%Y-%m-%d %H:%M')}",
            styles["Normal"],
        ),
        Spacer(1, 8),
    ]

    after_pipeline = context["stock_shed_gap_after_pipeline"]
    kpi_data = [
        ["Metric", "Value", "Notes"],
        [
            "Inventory / Target",
            f"{context['inv_count']} / {context['stock_shed_target'] or 'Not Set'}",
            f"{context['stock_shed_gap']} below target in stock"
            if context["stock_shed_gap"]
            else "At or above target in stock",
        ],
        ["On Order", context["pipeline_count"], "GAGA-coded stock sheds on order"],
        [
            "Inventory + Pipeline / Target",
            f"{context['total']} / {context['stock_shed_target'] or 'Not Set'}",
            _format_after_pipeline(after_pipeline),
        ],
        [
            "Moved to Sold: Last 30 Days",
            context["sold_last_month_count"],
            "Date moved to Sold; customer orders may have been sold earlier",
        ],
        ["Stock sales", context["stock_sale_count"], "Sold from inventory"],
        ["Customer orders", context["customer_order_count"], "Includes orders received"],
        ["Unknown", context["unknown_sale_count"], "Sale origin not recorded"],
    ]
    story.append(_table(kpi_data, widths=[45 * mm, 35 * mm, 95 * mm]))
    story.append(Spacer(1, 10))

    width_data = [["Width", "In Stock", "On Order", "Total"]]
    width_data.extend(
        [row["label"], row["inv"], row["pipeline"], row["total"]]
        for row in context["width_rows"]
    )
    story.append(_section_title("Inventory + Pipeline by Width", styles))
    story.append(_table(width_data or [["Width", "In Stock", "On Order", "Total"]]))
    story.append(Spacer(1, 10))

    sales_data = [["Width", "Sold Last 30 Days"]]
    sales_data.extend(
        [row["label"], row["count"]]
        for row in context["sold_last_month_width_rows"]
    )
    story.append(_section_title("Sold Last 30 Days by Width", styles))
    story.append(_table(sales_data))
    story.append(Spacer(1, 10))

    supply_data = [
        ["Width", "Inventory + Pipeline", "Sold Last 30 Days", "Months of Supply"]
    ]
    for row in context["months_of_supply_rows"]:
        months = (
            f"{row['months_of_supply']:.1f}"
            if row["months_of_supply"] is not None
            else "No recent sales"
        )
        supply_data.append([row["label"], row["total"], row["sold"], months])
    story.append(_section_title("Directional Months of Supply", styles))
    story.append(_table(supply_data))

    doc.build(story)
    buffer.seek(0)
    response = HttpResponse(buffer, content_type="application/pdf")
    response["Content-Disposition"] = 'attachment; filename="executive_report.pdf"'
    return response

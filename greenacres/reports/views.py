# file: reports/views.py

from datetime import datetime
from io import BytesIO

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import IntegerField
from django.db.models.functions import Cast
from django.http import HttpResponse
from django.shortcuts import render
from inventory.inventory_report import InventoryReport
from inventory.models import Shed, ShedOption
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph

from .querying.inventory_explorer import parse_params, build_queryset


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
    # Parse & validate; ignore bad inputs
    year = _to_int(request.GET.get("year"), 1900, 9999)
    month = _to_int(request.GET.get("month"), 1, 12)

    sheds = Shed.objects.filter(status="sold")
    if year is not None:
        sheds = sheds.filter(pickup_date__year=year)
    if month is not None:
        sheds = sheds.filter(pickup_date__month=month)

    context = {
        "sheds": sheds.order_by("-pickup_date"),
        "year": year,
        "month": month,
    }
    return render(request, "reports/sold_report.html", context)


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
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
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


# If you also generate via InventoryReport(...).generate(), pass a numerically sorted queryset:
def inventory_report(request):
    sheds = (
        Shed.objects.filter(status="inv")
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
    params = parse_params(request.GET)
    qs = build_queryset(params).order_by("status", "serial")

    count = qs.count()
    paginator = Paginator(qs, 50)
    page_obj = paginator.get_page(request.GET.get("page"))

    selected_opt_all = [int(x) for x in request.GET.getlist("opt_all") if x.isdigit()]
    selected_opt_exclude = [
        int(x) for x in request.GET.getlist("opt_exclude") if x.isdigit()
    ]

    context = {
        "params": params,
        "count": count,
        "page_obj": page_obj,
        "options": ShedOption.objects.all(),
        "scope_choices": [
            ("inventory", "Inventory"),
            ("pipeline", "Pipeline"),
            ("both", "Both"),
            ("sold", "Sold"),
        ],
        "status_labels": dict(Shed.Status.choices),
        "selected_opt_all": selected_opt_all,
        "selected_opt_exclude": selected_opt_exclude,
        "width_choices": Shed.Width.choices,
        "length_choices": Shed.Length.choices,
        "style_choices": Shed.Style.choices,
        "color_choices": Shed.Color.choices,
        "roof_choices": Shed.RoofingColor.choices,
        "door_location_choices": Shed.DoorLocation.choices,
    }
    return render(request, "reports/inventory_explorer.html", context)

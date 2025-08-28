from datetime import datetime
from io import BytesIO

from django.http import HttpResponse
from django.shortcuts import render
from inventory.inventory_report import InventoryReport
from inventory.models import Shed
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
# ReportLab imports
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph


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
    year = request.GET.get("year")
    month = request.GET.get("month")

    sheds = Shed.objects.filter(status="sold")
    if year:
        sheds = sheds.filter(pickup_date__year=year)
    if month:
        sheds = sheds.filter(pickup_date__month=month)

    context = {
        "sheds": sheds.order_by("-pickup_date"),
        "year": year,
        "month": month,
    }
    return render(request, "reports/sold_report.html", context)


def inventory_report(request):
    """Printable inventory report (HTML)."""
    sheds = Shed.objects.filter(status="inv").order_by("width", "length", "style")
    return render(request, "reports/inventory_report.html", {"sheds": sheds})


def inventory_report_pdf(request):
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter)

    sheds = Shed.objects.filter(status="inv").order_by("width", "length")
    shed_count = sheds.count()

    styles = getSampleStyleSheet()
    story = []

    # Title
    story.append(Paragraph("Inventory Report", styles["Title"]))

    # Subtitle: timestamp + shed count
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    subtitle_text = f"Generated {timestamp} — Total Sheds in Inventory: {shed_count}"
    story.append(Paragraph(subtitle_text, styles["Normal"]))

    # Add some spacing
    story.append(Paragraph("<br/><br/>", styles["Normal"]))

    # Table header and rows
    data = [["Serial", "Width", "Length", "Siding Color", "Trim Color", "Door Location"]]
    for shed in sheds:
        data.append([
            shed.serial,
            shed.get_width_display(),
            shed.get_length_display(),
            shed.get_siding_color_display(),
            shed.get_trim_color_display(),
            shed.get_door_location_display() if shed.door_location else "",
        ])

    table = Table(data, repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.grey),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 10),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 8),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.black),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.whitesmoke, colors.lightgrey]),
    ]))

    story.append(table)

    # Page number callback
    def draw_page_number(canvas, doc):
        page_num = canvas.getPageNumber()
        text = f"Page {page_num}"
        canvas.setFont("Helvetica", 9)
        canvas.drawRightString(200 * mm, 15 * mm, text)

    doc.build(story, onLaterPages=draw_page_number, onFirstPage=draw_page_number)

    buffer.seek(0)
    return HttpResponse(buffer, content_type="application/pdf")


def inventory_report(request):
    sheds = Shed.objects.filter(status="inv")
    report = InventoryReport(sheds)
    buffer = report.generate()

    response = HttpResponse(buffer, content_type="application/pdf")
    response["Content-Disposition"] = "inline; filename=inventory_report.pdf"
    return response

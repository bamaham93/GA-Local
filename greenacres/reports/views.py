from django.db.models import IntegerField
from django.db.models.functions import Cast
from django.shortcuts import render
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from django.http import HttpResponse
from django.db.models import IntegerField
from django.db.models.functions import Cast
from inventory.models import Shed
from reportlab.lib.pagesizes import letter
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib import colors
from datetime import date
from datetime import datetime



# from weasyprint import HTML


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
    # Query sheds currently in inventory, with width/length cast to integers for proper sorting
    sheds = (
        Shed.objects.filter(status="inv")
        .annotate(width_int=Cast("width", IntegerField()), length_int=Cast("length", IntegerField()))
        .order_by("width_int", "length_int", "style", "serial")
    )

    # Create PDF response
    response = HttpResponse(content_type="application/pdf")
    response["Content-Disposition"] = "inline; filename=inventory_report.pdf"

    # Document setup
    doc = SimpleDocTemplate(response, pagesize=letter)
    elements = []
    styles = getSampleStyleSheet()

    # Title + Date
    elements.append(Paragraph("Current Inventory Report", styles["Title"]))
    elements.append(
        Paragraph(f"Generated on {datetime.now().strftime('%B %d, %Y %I:%M %p')}", styles["Normal"])
    )
    elements.append(Spacer(1, 12))
    # elements.append(Paragraph("Current Inventory Report", styles["Title"]))
    # elements.append(Paragraph(f"Generated on {date.today().strftime('%B %d, %Y')}", styles["Normal"]))
    # elements.append(Spacer(1, 12))

    # Table header + rows
    data = [["Width", "Length", "Serial", "Style", "Siding", "Trim", "Door Location"]]
    for shed in sheds:
        data.append([
            shed.width,
            shed.length,
            shed.serial,
            shed.get_style_display(),
            shed.get_siding_color_display(),
            shed.get_trim_color_display(),
            shed.get_door_location_display() if shed.door_location else "",
        ])

    # Create table
    table = Table(data, repeatRows=1)
    style = TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.grey),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 12),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.black),
    ])

    # Add striped row backgrounds
    for i, _ in enumerate(data[1:], start=1):  # skip header row
        bg_color = colors.whitesmoke if i % 2 == 0 else colors.lightgrey
        style.add("BACKGROUND", (0, i), (-1, i), bg_color)

    table.setStyle(style)
    elements.append(table)

    # Build PDF
    doc.build(elements)
    return response


from django.http import HttpResponse
from inventory.models import Shed
from inventory.inventory_report import InventoryReport


def inventory_report(request):
    sheds = Shed.objects.filter(status="inv")
    report = InventoryReport(sheds)
    buffer = report.generate()

    response = HttpResponse(buffer, content_type="application/pdf")
    response["Content-Disposition"] = "inline; filename=inventory_report.pdf"
    return response

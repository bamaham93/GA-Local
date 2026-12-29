"""Downloadable two-page PDF of a Designer design, for CrossCut staff."""

import json
import re
from io import BytesIO
from xml.sax.saxutils import escape

from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST
from inventory.models import Shed
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    Image,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from .designer import MAX_DESIGN_IMAGE_BYTES, PNG_SIGNATURE

MAX_ROWS = 40
# Room for the long "Imported Options" row of a design opened from a shed.
MAX_VALUE = 4000
MAX_NOTES = 2000
MAX_ID = 40
CONTENT_WIDTH = letter[0] - inch
PICTURE_HEIGHT = 4.3 * inch


def _details(raw):
    try:
        rows = json.loads(raw)
    except ValueError:
        rows = None
    if (
        not isinstance(rows, list)
        or not 1 <= len(rows) <= MAX_ROWS
        or not all(
            isinstance(row, list)
            and len(row) == 2
            and all(isinstance(value, str) for value in row)
            and len(row[0]) <= 80
            and len(row[1]) <= MAX_VALUE
            for row in rows
        )
    ):
        raise ValueError("Design details are missing or too long.")
    return rows


def _picture(upload):
    if not upload or upload.size > MAX_DESIGN_IMAGE_BYTES:
        raise ValueError("A design picture is missing or too large.")
    data = upload.read()
    if not data.startswith(PNG_SIGNATURE):
        raise ValueError("A design picture is not a valid PNG.")
    try:
        image = Image(BytesIO(data))
        scale = min(
            CONTENT_WIDTH / image.imageWidth, PICTURE_HEIGHT / image.imageHeight
        )
    except Exception as error:
        raise ValueError("A design picture could not be read.") from error
    image.drawWidth = image.imageWidth * scale
    image.drawHeight = image.imageHeight * scale
    return image


def _text(value):
    # The built-in PDF fonts have no prime marks (as in "4′ Loft").
    value = value.replace("′", "'").replace("″", '"')
    return escape(value).replace("\n", "<br/>")


def build_report(view_3d, view_top, rows, notes, serial, customer_id):
    styles = getSampleStyleSheet()
    body, heading = styles["BodyText"], styles["Heading2"]
    identity = (
        f"<b>Customer ID:</b> {_text(customer_id) or '________'}"
        f"&nbsp;&nbsp;&nbsp;&nbsp;<b>Serial:</b> {_text(serial) or '________'}"
        f"&nbsp;&nbsp;&nbsp;&nbsp;<b>Date:</b> {timezone.localdate():%m/%d/%Y}"
    )
    table = Table(
        [
            [Paragraph(f"<b>{_text(label)}</b>", body), Paragraph(_text(value), body)]
            for label, value in rows
        ],
        colWidths=[1.6 * inch, CONTENT_WIDTH - 1.6 * inch],
        # A long options note can be taller than a page.
        splitInRow=1,
    )
    table.setStyle(
        TableStyle(
            [
                ("LINEBELOW", (0, 0), (-1, -1), 0.5, colors.lightgrey),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    story = [
        Paragraph("Shed Design Report", styles["Title"]),
        Paragraph(identity, body),
        Paragraph("3D view", heading),
        view_3d,
        Paragraph("Top view", heading),
        view_top,
        PageBreak(),
        Paragraph("Design details", heading),
        Paragraph(identity, body),
        Spacer(1, 10),
        table,
    ]
    if notes:
        story += [Paragraph("Notes", heading), Paragraph(_text(notes), body)]
    buffer = BytesIO()
    SimpleDocTemplate(
        buffer,
        pagesize=letter,
        title="Shed Design Report",
        leftMargin=0.5 * inch,
        rightMargin=0.5 * inch,
        topMargin=0.3 * inch,
        bottomMargin=0.3 * inch,
    ).build(story)
    return buffer.getvalue()


def _shed_customer(serial):
    """The customer code on the CrossCut shed with this serial, if unambiguous."""
    if not serial:
        return ""
    sheds = list(Shed.objects.filter(serial=serial.upper())[:2])
    return (sheds[0].customer_code or "") if len(sheds) == 1 else ""


@login_required
@never_cache
@require_POST
def design_report(request):
    if not request.user.groups.exists():
        return JsonResponse({"error": "CrossCut access is required."}, status=403)
    serial = request.POST.get("serial", "").strip()
    customer_id = request.POST.get("customer_id", "").strip()
    notes = request.POST.get("notes", "").strip()
    try:
        if max(len(serial), len(customer_id)) > MAX_ID or len(notes) > MAX_NOTES:
            raise ValueError("Shorten the serial, customer ID or notes.")
        pdf = build_report(
            _picture(request.FILES.get("view_3d")),
            _picture(request.FILES.get("view_top")),
            _details(request.POST.get("details", "")),
            notes,
            serial,
            customer_id or _shed_customer(serial),
        )
    except ValueError as error:
        return JsonResponse({"error": str(error)}, status=400)
    response = HttpResponse(pdf, content_type="application/pdf")
    slug = re.sub(r"[^A-Za-z0-9_-]+", "-", serial).strip("-") or "design"
    response["Content-Disposition"] = f'attachment; filename="shed-report-{slug}.pdf"'
    return response

"""One-page PDF of a Designer design for the customer to take home."""

import re
from io import BytesIO

from django.contrib.auth.decorators import login_required
from django.contrib.staticfiles import finders
from django.http import HttpResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST
from PIL import Image as PILImage
from PIL import ImageChops
from reportlab.lib.colors import Color, HexColor
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Paragraph, Table, TableStyle

from .designer import MAX_DESIGN_IMAGE_BYTES, PNG_SIGNATURE, SALES_EMAIL
from .designer_report import _details, _text

SALES_PHONE = "(770) 792-0156"
WEBSITE = "www.greenacresoutdoor.com"
MAX_NAME = 80
MAX_SHEET_NOTES = 600
MAX_IMAGE_PIXELS = 12_000_000

PAGE_WIDTH, PAGE_HEIGHT = letter
MARGIN = 0.5 * inch
WIDTH = PAGE_WIDTH - 2 * MARGIN
GAP = 0.25 * inch
COLUMN = (WIDTH - GAP) / 2
HEADER_HEIGHT = 1.42 * inch
FOOTER_HEIGHT = 0.62 * inch
PLAN_HEIGHT = 1.45 * inch
PICTURE_MIN, PICTURE_MAX = 2.5 * inch, 4.3 * inch
# Largest first. Long designs step down until everything fits on the page.
TEXT_SIZES = (10, 9.5, 9, 8.5, 8, 7.5)

GREEN, INK, MUTED, LINE = (
    HexColor(value) for value in ("#006a51", "#222222", "#666666", "#d9d9d9")
)

BUILDING = (
    "Style",
    "Size",
    "Siding",
    "Siding Color",
    "Trim Level",
    "Trim Color",
    "Roofing",
    "Roof Color",
    "Wall Height",
    "Wall Raise",
    "Wall Framing",
    "Porch",
    "Dormer",
)
OPENINGS = (
    "Front Wall",
    "Back Wall",
    "Left Gable",
    "Right Gable",
    "Garage Door",
    "Door Color",
    "Shutter Color",
)


def _picture(upload):
    """The PNG from the browser with its empty border trimmed, and its background.

    It is stored as a JPEG, which keeps the PDF small.
    """
    if not upload or upload.size > MAX_DESIGN_IMAGE_BYTES:
        raise ValueError("A design picture is missing or too large.")
    data = upload.read()
    if not data.startswith(PNG_SIGNATURE):
        raise ValueError("A design picture is not a valid PNG.")
    try:
        image = PILImage.open(BytesIO(data))
        if image.width * image.height > MAX_IMAGE_PIXELS:
            raise ValueError("too many pixels")
        image = image.convert("RGB")
        background = image.getpixel((0, 0))
        blank = PILImage.new("RGB", image.size, background)
        box = ImageChops.difference(image, blank).getbbox()
        if box:
            image = image.crop(box)
        output = BytesIO()
        image.save(output, "JPEG", quality=90)
    except Exception as error:
        raise ValueError("A design picture could not be read.") from error
    output.seek(0)
    return ImageReader(output), Color(*(part / 255 for part in background))


def _split(rows):
    """Sort rows into the sheet's sections. Unknown rows are kept under Options."""
    known = {label: index for index, label in enumerate(BUILDING + OPENINGS)}
    ordered = sorted(rows, key=lambda row: known.get(row[0], len(known)))
    return (
        [row for row in ordered if row[0] in BUILDING],
        [row for row in ordered if row[0] in OPENINGS],
        [row for row in ordered if row[0] not in known],
    )


def _section(title, rows, width, size):
    body = ParagraphStyle(
        "body", fontName="Helvetica", fontSize=size, leading=size * 1.2, textColor=INK
    )
    label_style = ParagraphStyle("label", parent=body, textColor=MUTED)
    head = ParagraphStyle(
        "head",
        parent=body,
        fontName="Helvetica-Bold",
        fontSize=size + 1,
        leading=(size + 1) * 1.2,
        textColor=GREEN,
    )
    label_width = 1.15 * inch
    table = Table(
        [[Paragraph(title, head), ""]]
        + [
            [Paragraph(_text(label), label_style), Paragraph(_text(value), body)]
            for label, value in rows
        ],
        colWidths=[label_width, width - label_width],
    )
    table.setStyle(
        TableStyle(
            [
                ("SPAN", (0, 0), (-1, 0)),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 1.6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 1.6),
                ("LINEBELOW", (0, 0), (-1, 0), 1, GREEN),
                ("LINEBELOW", (0, 1), (-1, -1), 0.4, LINE),
            ]
        )
    )
    return table, table.wrap(width, PAGE_HEIGHT)[1]


def _fit(canvas, picture, x, y, width, height, pad=8):
    """Center a picture in a panel of its own background color."""
    image, background = picture
    canvas.setFillColor(background)
    canvas.rect(x, y, width, height, stroke=0, fill=1)
    image_width, image_height = image.getSize()
    scale = min((width - 2 * pad) / image_width, (height - 2 * pad) / image_height)
    w, h = image_width * scale, image_height * scale
    canvas.drawImage(image, x + (width - w) / 2, y + (height - h) / 2, w, h)


def _line(canvas, text, x, y, width, font, size, color=INK, right=False):
    """Draw one line, shrinking it if it is wider than the space."""
    while size > 6 and canvas.stringWidth(text, font, size) > width:
        size -= 0.5
    canvas.setFont(font, size)
    canvas.setFillColor(color)
    (canvas.drawRightString if right else canvas.drawString)(x, y, text)


def _plain(value):
    return value.replace("\u2032", "'").replace("\u2033", '"')


def _header(canvas, facts):
    top = PAGE_HEIGHT - MARGIN
    logo = finders.find("shed_designer/logo.png")
    if logo:
        canvas.drawImage(
            logo,
            MARGIN,
            top - 0.56 * inch,
            1.66 * inch,
            0.56 * inch,
            mask="auto",
        )
    right = PAGE_WIDTH - MARGIN
    for index, text in enumerate(
        ("Green Acres Outdoor Living, Marietta, Georgia", SALES_PHONE, SALES_EMAIL)
    ):
        font = "Helvetica-Bold" if index == 0 else "Helvetica"
        _line(
            canvas, text, right, top - 10 - index * 13, 4 * inch, font, 9.5, right=True
        )
    title = f"{facts.get('Size', '')} {facts.get('Style', 'Shed')}".strip()
    _line(canvas, _plain(title), MARGIN, top - 0.96 * inch, WIDTH, "Helvetica-Bold", 22)

    parts = []
    size = re.fullmatch(r"([\d.]+)' × ([\d.]+)'", facts.get("Size", ""))
    if size:
        parts.append(f"{float(size[1]) * float(size[2]):g} sq ft")
    for name, color in (("Siding", "Siding Color"), ("Roofing", "Roof Color")):
        if facts.get(name):
            parts.append(", ".join(filter(None, (facts[name], facts.get(color)))))
    _line(
        canvas,
        _plain("  •  ".join(parts)),
        MARGIN,
        top - 1.2 * inch,
        WIDTH,
        "Helvetica",
        11,
        MUTED,
    )


def _footer(canvas, customer, prepared_by):
    y = MARGIN + FOOTER_HEIGHT - 10
    canvas.setStrokeColor(GREEN)
    canvas.line(MARGIN, y + 6, PAGE_WIDTH - MARGIN, y + 6)
    third = WIDTH / 3
    blank = "______________________"
    for index, (label, value) in enumerate(
        (
            ("Prepared for", customer or blank),
            ("Prepared by", prepared_by or blank),
            ("Date", f"{timezone.localdate():%m/%d/%Y}"),
        )
    ):
        x = MARGIN + index * third
        _line(canvas, label, x, y - 8, third - 10, "Helvetica", 8, MUTED)
        _line(canvas, _plain(value), x, y - 21, third - 10, "Helvetica-Bold", 10)
    _line(
        canvas,
        "This is a design idea, not a quote or an order. The picture and colors are "
        f"approximate. For pricing, call us or visit {WEBSITE}.",
        MARGIN,
        MARGIN,
        WIDTH,
        "Helvetica",
        8,
        MUTED,
    )


def build_sheet(view_3d, view_top, rows, *, notes="", customer="", prepared_by=""):
    building, openings, options = _split(rows)
    if notes:
        options = [*options, ["Notes", notes]]
    room = PAGE_HEIGHT - 2 * MARGIN - HEADER_HEIGHT - FOOTER_HEIGHT
    for size in TEXT_SIZES:
        left, left_height = _section("Your building", building, COLUMN, size)
        right, right_height = _section("Doors and windows", openings, COLUMN, size)
        columns = max(left_height, PLAN_HEIGHT + 20 + right_height)
        bottom, bottom_height = None, 0
        if options:
            bottom, bottom_height = _section("Options", options, WIDTH, size)
        picture = room - columns - bottom_height - 26
        if picture >= PICTURE_MIN:
            break
    else:
        raise ValueError(
            "This design has too much detail for one page. "
            "Shorten the notes, or download the full PDF report."
        )
    picture = min(picture, PICTURE_MAX)

    buffer = BytesIO()
    canvas = Canvas(buffer, pagesize=letter)
    canvas.setTitle("Shed Design")
    canvas.setAuthor("Green Acres Outdoor Living")
    _header(canvas, dict(rows))
    y = PAGE_HEIGHT - MARGIN - HEADER_HEIGHT - picture
    _fit(canvas, view_3d, MARGIN, y, WIDTH, picture)
    y -= 12
    left.drawOn(canvas, MARGIN, y - left_height)
    column = MARGIN + COLUMN + GAP
    _fit(canvas, view_top, column, y - PLAN_HEIGHT, COLUMN, PLAN_HEIGHT)
    _line(
        canvas,
        "Floor plan, seen from above. The front wall is at the bottom.",
        column,
        y - PLAN_HEIGHT - 10,
        COLUMN,
        "Helvetica",
        8,
        MUTED,
    )
    right.drawOn(canvas, column, y - PLAN_HEIGHT - 20 - right_height)
    if bottom:
        bottom.drawOn(canvas, MARGIN, y - columns - 10 - bottom_height)
    _footer(canvas, customer, prepared_by)
    canvas.save()
    return buffer.getvalue()


@login_required
@never_cache
@require_POST
def design_sheet(request):
    if not request.user.groups.exists():
        return JsonResponse({"error": "CrossCut access is required."}, status=403)
    customer = request.POST.get("customer", "").strip()
    notes = request.POST.get("notes", "").strip()
    try:
        if len(customer) > MAX_NAME or len(notes) > MAX_SHEET_NOTES:
            raise ValueError("Shorten the customer name or notes.")
        pdf = build_sheet(
            _picture(request.FILES.get("view_3d")),
            _picture(request.FILES.get("view_top")),
            _details(request.POST.get("details", "")),
            notes=notes,
            customer=customer,
            prepared_by=request.user.get_full_name(),
        )
    except ValueError as error:
        return JsonResponse({"error": str(error)}, status=400)
    response = HttpResponse(pdf, content_type="application/pdf")
    slug = re.sub(r"[^A-Za-z0-9_-]+", "-", customer).strip("-") or "design"
    response["Content-Disposition"] = f'attachment; filename="shed-design-{slug}.pdf"'
    return response

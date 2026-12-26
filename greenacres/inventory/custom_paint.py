"""Saved paint identification and shared buildsheet text drawing."""

import re

from reportlab.lib.colors import black, red, white
from reportlab.pdfbase.pdfmetrics import stringWidth

from .buildsheet_style import draw_underline, font_name

NOTES_TOKEN = re.compile(r"\{\{\s*notes\s*\}\}", re.IGNORECASE)


def has_notes_token(text):
    return bool(NOTES_TOKEN.search(text))


PAINT_COMPONENTS = (
    ("siding", "Siding", "siding"),
    ("trim", "Trim", "trim"),
    ("shutter", "Shutters", "shutters"),
    ("door", "Doors", "doors"),
    ("window_trim", "Window trim", "window_trim"),
    ("roofing", "Roof", "roofing"),
)


def custom_paints(shed):
    for part, label, column in PAINT_COMPONENTS:
        if getattr(shed, f"{part}_color", "") == "custom":
            yield part, label, column, (
                getattr(shed, f"{part}_custom_paint_code", "") or ""
            ), (getattr(shed, f"{part}_custom_paint_name", "") or "")


def paint_identification(shed, part):
    code = getattr(shed, f"{part}_custom_paint_code", "") or ""
    name = getattr(shed, f"{part}_custom_paint_name", "") or ""
    return "Custom paint" + (
        " — " + ", ".join(v for v in (code, name) if v) if code or name else ""
    )


def buildsheet_notes(shed):
    # Derived at render time: never append generated lines to the saved manual notes.
    manual = getattr(shed, "notes", "") or ""
    lines = [manual] if manual else []
    for part, label, _, code, name in custom_paints(shed):
        if code or name:
            line = f"{label}: {paint_identification(shed, part)}"
            if line not in manual.splitlines():
                lines.append(line)
    return "\n".join(lines)


def wrapped_lines(text, font, size, width):
    """Wrap explicit lines, breaking even a vendor code with no spaces."""
    lines = []
    for paragraph in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        remaining = paragraph
        while remaining and stringWidth(remaining, font, size) > width:
            count = 1
            while (
                count < len(remaining)
                and stringWidth(remaining[: count + 1], font, size) <= width
            ):
                count += 1
            space = remaining.rfind(" ", 0, count + 1)
            if space > 0:
                count = space + 1
            lines.append(remaining[:count])
            remaining = remaining[count:]
        lines.append(remaining)
    return lines


def draw_notes(pdf, text, rect, style, size=10):
    """Return overflow; keep the warning inside the configured box."""
    if not text:
        return False
    x, y, w, h = rect
    font = font_name(style.get("bold", False), style.get("italic", False))
    lines = wrapped_lines(text, font, size, max(1, w - 6))
    capacity = max(0, int((h - 6) / (size * 1.2)))
    overflow = len(lines) > capacity or any(
        stringWidth(line, font, size) > max(1, w - 6) for line in lines
    )
    pdf.saveState()
    pdf.setFillColor(white)
    pdf.rect(x, y, w, h, fill=1, stroke=0)
    pdf.setFillColor(black)
    pdf.setFont(font, size)
    for index, line in enumerate(lines[: max(0, capacity - int(overflow))]):
        if stringWidth(line, font, size) > max(1, w - 6):
            continue
        baseline = y + h - 3 - size - index * size * 1.2
        pdf.drawString(x + 3, baseline, line)
        if style.get("underline"):
            draw_underline(pdf, line, x + 3, baseline, font, size, black)
    if overflow:
        pdf.setFillColor(white)
        pdf.rect(x, y, w, min(h, 13), fill=1, stroke=0)
        pdf.setFillColor(red)
        pdf.setFont("Helvetica-Bold", min(8, max(1, w / 48)))
        pdf.drawString(x + 2, y + 3, "NOTES OVERFLOW: revise layout before release")
        pdf.setStrokeColor(red)
        pdf.rect(x, y, w, h)
    pdf.restoreState()
    return overflow


def draw_vertical_code(pdf, code, rect):
    """Clockwise rotation makes the code read from the top of its column down."""
    if not code:
        return False
    x, y, w, h = rect
    size = min(12, w - 6, (h - 6) / max(1, stringWidth(code, "Helvetica-Bold", 1)))
    if size < 6 or "\n" in code or "\r" in code:
        return True
    pdf.saveState()
    pdf.setFillColor(white)
    pdf.rect(x + 1, y + 1, w - 2, h - 2, fill=1, stroke=0)
    pdf.translate(x + w / 2 - size * 0.35, y + h - 3)
    pdf.rotate(-90)
    pdf.setFillColor(black)
    pdf.setFont("Helvetica-Bold", size)
    pdf.drawString(0, 0, code)
    pdf.restoreState()
    return False


def overflow_notes_pages(pdf, shed):
    """Preview-only continuation keeps every instruction available for correction."""
    text = buildsheet_notes(shed)
    if not text:
        return
    lines = wrapped_lines(text, "Helvetica", 10, 550)
    for first in range(0, len(lines), 55):
        pdf.showPage()
        pdf.setFillColor(red)
        pdf.setFont("Helvetica-Bold", 12)
        pdf.drawString(
            30, 760, "NOTES OVERFLOW — revise the one-page layout before release"
        )
        pdf.setFillColor(black)
        pdf.setFont("Helvetica", 10)
        for index, line in enumerate(lines[first : first + 55]):
            pdf.drawString(30, 735 - index * 12, line)

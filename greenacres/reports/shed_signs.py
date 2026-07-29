from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from django.conf import settings
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas


SIGN_COLUMNS = 2
SIGN_ROWS = 3
SIGNS_PER_PAGE = SIGN_COLUMNS * SIGN_ROWS


@dataclass(frozen=True)
class ShedSignFonts:
    regular: str = "Helvetica"
    primary: str = "Helvetica-Oblique"


def _font_path(setting_name: str, fallback_name: str) -> Path:
    configured = getattr(settings, setting_name, None)
    if configured:
        return Path(configured)
    return Path(settings.BASE_DIR) / "static" / "fonts" / fallback_name


def resolve_shed_sign_fonts() -> ShedSignFonts:
    """
    Register the optional shed-sign TTF files when present.

    The shed signs use Noto Serif Regular 400 Italic from Google Fonts:
    - static/fonts/shed-sign-regular-400-italic.ttf

    The path can also be overridden with SHED_SIGN_FONT_REGULAR_ITALIC_PATH in
    Django settings.
    """
    primary_path = _font_path(
        "SHED_SIGN_FONT_REGULAR_ITALIC_PATH",
        "shed-sign-regular-400-italic.ttf",
    )
    if not primary_path.exists():
        return ShedSignFonts()

    primary_name = "ShedSign-Regular400Italic"
    registered = set(pdfmetrics.getRegisteredFontNames())
    if primary_name not in registered:
        pdfmetrics.registerFont(TTFont(primary_name, str(primary_path)))

    return ShedSignFonts(primary=primary_name)


def generate_shed_signs_pdf(sheds) -> BytesIO:
    buffer = BytesIO()
    page_width, page_height = letter
    pdf = canvas.Canvas(buffer, pagesize=letter)
    fonts = resolve_shed_sign_fonts()

    sheds = list(sheds)
    if not sheds:
        _draw_empty_page(pdf, page_width, page_height, fonts)
    else:
        for index, shed in enumerate(sheds):
            if index and index % SIGNS_PER_PAGE == 0:
                pdf.showPage()

            slot = index % SIGNS_PER_PAGE
            col = slot % SIGN_COLUMNS
            row = slot // SIGN_COLUMNS
            x, y, width, height = _cell_bounds(page_width, page_height, col, row)
            _draw_sign(pdf, x, y, width, height, shed, fonts)

    pdf.save()
    buffer.seek(0)
    return buffer


def _cell_bounds(page_width: float, page_height: float, col: int, row: int):
    margin = 0.25 * inch
    gutter = 0.10 * inch
    cell_width = (page_width - 2 * margin - gutter) / SIGN_COLUMNS
    cell_height = (page_height - 2 * margin - (SIGN_ROWS - 1) * gutter) / SIGN_ROWS
    x = margin + col * (cell_width + gutter)
    y = page_height - margin - (row + 1) * cell_height - row * gutter
    return x, y, cell_width, cell_height


def _draw_empty_page(pdf, page_width: float, page_height: float, fonts: ShedSignFonts):
    pdf.setFillColor(colors.HexColor("#233823"))
    pdf.setFont(fonts.primary, 24)
    pdf.drawCentredString(page_width / 2, page_height / 2 + 12, "No Shed Signs")
    pdf.setFillColor(colors.HexColor("#555555"))
    pdf.setFont(fonts.regular, 12)
    pdf.drawCentredString(
        page_width / 2,
        page_height / 2 - 12,
        "No sheds matched the selected filters.",
    )


def _draw_sign(
    pdf,
    x: float,
    y: float,
    width: float,
    height: float,
    shed,
    fonts: ShedSignFonts,
):
    padding = 0.18 * inch
    center_x = x + width / 2
    top_y = y + height

    pdf.setStrokeColor(colors.HexColor("#222222"))
    pdf.setLineWidth(0.75)
    pdf.rect(x, y, width, height)

    pdf.setStrokeColor(colors.HexColor("#4b8b3b"))
    pdf.setLineWidth(2)
    pdf.line(
        x + padding,
        top_y - 0.34 * inch,
        x + width - padding,
        top_y - 0.34 * inch,
    )

    style = _safe_choice_display(shed, "style")
    length = _safe_choice_display(shed, "length")
    width_value = _safe_choice_display(shed, "width")
    serial = str(getattr(shed, "serial", "") or "").strip()

    pdf.setFillColor(colors.HexColor("#233823"))
    _draw_fitted_centered(
        pdf,
        style,
        center_x,
        top_y - 1.12 * inch,
        width - 2 * padding,
        fonts.primary,
        max_size=34,
        min_size=18,
    )

    pdf.setFillColor(colors.HexColor("#111111"))
    _draw_fitted_centered(
        pdf,
        f"{width_value}' WIDE",
        center_x,
        y + 1.48 * inch,
        width - 2 * padding,
        fonts.primary,
        max_size=38,
        min_size=22,
    )
    _draw_fitted_centered(
        pdf,
        f"{length}' LONG",
        center_x,
        y + 0.88 * inch,
        width - 2 * padding,
        fonts.primary,
        max_size=38,
        min_size=22,
    )

    pdf.setFillColor(colors.HexColor("#5f6f5f"))
    _draw_fitted_centered(
        pdf,
        serial,
        center_x,
        y + 0.28 * inch,
        width - 2 * padding,
        fonts.regular,
        max_size=11,
        min_size=8,
    )


def _safe_choice_display(shed, field_name: str) -> str:
    display = getattr(shed, f"get_{field_name}_display", None)
    if callable(display):
        value = display()
    else:
        value = getattr(shed, field_name, "")
    return str(value or "").strip()


def _draw_fitted_centered(
    pdf,
    text: str,
    center_x: float,
    y: float,
    max_width: float,
    font_name: str,
    max_size: int,
    min_size: int,
):
    font_size = max_size
    while (
        font_size > min_size
        and pdfmetrics.stringWidth(text, font_name, font_size) > max_width
    ):
        font_size -= 1
    pdf.setFont(font_name, font_size)
    pdf.drawCentredString(center_x, y, text)

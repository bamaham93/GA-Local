"""Optional per-element text and line styling shared by both buildsheet formats.

Every key is optional.  A layout without them keeps the renderer's own
defaults, so existing buildsheets print exactly as before.
"""

from math import isfinite

from reportlab.pdfbase.pdfmetrics import stringWidth

TEXT_STYLE_KEYS = ("bold", "italic", "underline")
STROKE_KEY = "stroke_width_pt"
MIN_STROKE_PT, MAX_STROKE_PT = 0.25, 6
# Line widths for elements without their own, in points. A generated layout can
# change them for its whole page under "Line defaults" in the editor.
MARK_WIDTH, LINE_WIDTH = "mark_width_pt", "line_width_pt"
STANDARD_WIDTHS = {MARK_WIDTH: 2, LINE_WIDTH: 0.7}


def style_values(raw):
    """Return the validated style keys present in an element."""
    result = {}
    for key in TEXT_STYLE_KEYS:
        if key in raw:
            if type(raw[key]) is not bool:
                raise ValueError("Bold, italic and underline must be on or off.")
            result[key] = raw[key]
    if STROKE_KEY in raw:
        result[STROKE_KEY] = _width(raw[STROKE_KEY])
    return result


def _width(value):
    if (
        type(value) not in (int, float)
        or not isfinite(value)
        or not MIN_STROKE_PT <= value <= MAX_STROKE_PT
        or not float(value * 4).is_integer()
    ):
        raise ValueError("Line width must be between 0.25 and 6 points, in 0.25 steps.")
    return value


def default_widths(raw):
    """Return the layout's own default widths. Missing ones stay standard."""
    if not isinstance(raw, dict) or raw.keys() - STANDARD_WIDTHS.keys():
        raise ValueError("Invalid line defaults.")
    return {key: _width(value) for key, value in raw.items()}


def font_name(bold=False, italic=False):
    suffix = ("Bold" if bold else "") + ("Oblique" if italic else "")
    return f"Helvetica-{suffix}" if suffix else "Helvetica"


def draw_underline(pdf, text, x, baseline, font, size, ink):
    """Underline a left-aligned run of text without leaking graphics state."""
    if not text:
        return
    pdf.saveState()
    pdf.setStrokeColor(ink)
    pdf.setLineWidth(size * 0.06)
    y = baseline - size * 0.12
    pdf.line(x, y, x + stringWidth(text, font, size), y)
    pdf.restoreState()

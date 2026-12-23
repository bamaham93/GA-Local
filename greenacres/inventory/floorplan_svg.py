"""Show the buildsheet floorplan on a web page.

``draw_floorplan`` stays the only floorplan renderer. This adapter records the few
drawing calls it makes as SVG, so the page and the printed buildsheet share the
same linework and positions.
"""

from html import escape

from django.utils.safestring import mark_safe

from .buildsheet_floorplan import draw_floorplan


class _Clip:
    def rect(self, *args):
        pass


class _SvgCanvas:
    """The subset of a ReportLab canvas used by draw_floorplan. PDF y points up."""

    def __init__(self, height):
        self.height = height
        self.parts = []
        self.font_size = 8

    def saveState(self):
        pass

    restoreState = saveState

    def beginPath(self):
        return _Clip()

    def clipPath(self, *args, **kwargs):
        pass

    setStrokeColor = setFillColor = setLineWidth = clipPath

    def setFont(self, _name, size):
        self.font_size = size

    def line(self, x1, y1, x2, y2):
        self.parts.append(
            f'<line x1="{x1:.2f}" y1="{self.height - y1:.2f}" '
            f'x2="{x2:.2f}" y2="{self.height - y2:.2f}"/>'
        )

    def rect(self, x, y, width, height, **_):
        self.parts.append(
            f'<rect x="{x:.2f}" y="{self.height - y - height:.2f}" '
            f'width="{width:.2f}" height="{height:.2f}"/>'
        )

    def _text(self, x, y, text, anchor):
        self.parts.append(
            f'<text x="{x:.2f}" y="{self.height - y:.2f}" font-size="{self.font_size:.2f}" '
            f'text-anchor="{anchor}" stroke="none" fill="currentColor">{escape(str(text))}</text>'
        )

    def drawCentredString(self, x, y, text):
        self._text(x, y, text, "middle")

    def drawString(self, x, y, text):
        self._text(x, y, text, "start")


def floorplan_svg(shed, width=300):
    """SVG markup, or an empty string when the shed has no usable size."""
    try:
        ratio = float(shed.width) / float(shed.length)
    except (TypeError, ValueError, ZeroDivisionError):
        return ""
    if not 0 < ratio < 20:
        return ""
    height = max(90, (width - 16) * ratio + 16)
    canvas = _SvgCanvas(height)
    draw_floorplan(canvas, (0, 0, width, height), shed)
    if not canvas.parts:
        return ""
    return mark_safe(  # numbers and escaped text only
        f'<svg viewBox="0 0 {width} {height:.0f}" role="img" '
        f'aria-label="Floorplan with the front wall at the bottom" fill="none" '
        f'stroke="currentColor" stroke-width="1" font-family="Helvetica, Arial, sans-serif">'
        f'{"".join(canvas.parts)}</svg>'
    )

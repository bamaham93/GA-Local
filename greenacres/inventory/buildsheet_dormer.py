"""Monochrome buildsheet detail for the saved dormer option(s)."""

from collections import Counter
from dataclasses import dataclass

from reportlab.lib.colors import black
from reportlab.pdfbase.pdfmetrics import stringWidth

from .designer_option_mapping import DORMERS, option_mapping


@dataclass(frozen=True)
class Linework:
    """Vector paths in drawing-local coordinates (Y increases upward).

    Each path is a sequence of points. Repeat the first point to close it.
    """

    width: float
    height: float
    paths: tuple = ()


# These are schematic details, based on Jacob's supplied hand sketches.
# The paths preserve the outlines without asserting construction dimensions.
TRANSOM = Linework(
    130,
    62,
    paths=(
        ((3, 3), (104, 3), (104, 32), (3, 32), (3, 3)),
        ((3, 32), (26, 59)),
        ((104, 32), (127, 59), (104, 3)),
        # Six continuous transom panes, represented by five divider lines.
        *tuple(((x, 6), (x, 29)) for x in (20, 37, 54, 71, 88)),
    ),
)

COUNTRY = Linework(
    130,
    69,
    paths=(
        ((3, 3), (104, 3), (104, 42), (3, 42), (3, 3)),
        ((3, 42), (26, 66)),
        ((104, 42), (127, 66), (104, 3)),
        # Three evenly spaced, square picture windows.
        *tuple(
            ((x, 12), (x + 20, 12), (x + 20, 32), (x, 32), (x, 12))
            for x in (12, 44, 76)
        ),
    ),
)

REVERSE_GABLE = Linework(
    75,
    85,
    paths=(
        ((3, 3), (29, 45), (52, 3), (3, 3)),
        ((29, 45), (72, 82), (52, 3)),
    ),
)

ARTWORK = {
    "transom": TRANSOM,
    "country": COUNTRY,
    "frontier": COUNTRY,
    # The doors variant shares the same dormer family illustration. The
    # distinct label identifies the actual selected option; the shed's wall
    # doors/windows remain separate from the roof detail.
    "country_doors": COUNTRY,
    "reverse_gable": REVERSE_GABLE,
}


def draw_linework(pdf, rect, artwork):
    """Center and aspect-fit an illustration without scaling the stroke weight."""
    x, y, width, height = rect
    if width <= 0 or height <= 0:
        return
    scale = min(width / artwork.width, height / artwork.height)
    ox = x + (width - artwork.width * scale) / 2
    oy = y + (height - artwork.height * scale) / 2

    def point(a, b):
        return ox + a * scale, oy + b * scale

    # Keep strokes readable at normal print sizes and proportionate in tiny
    # placeholder boxes. All drawing coordinates remain vectors.
    pdf.setLineWidth(min(0.8, width / 60, height / 60))
    pdf.setLineJoin(1)
    pdf.setLineCap(1)
    for coords in artwork.paths:
        if len(coords) < 2:
            continue
        path = pdf.beginPath()
        path.moveTo(*point(*coords[0]))
        for coord in coords[1:]:
            path.lineTo(*point(*coord))
        pdf.drawPath(path, stroke=1, fill=0)


def dormer_selections(shed):
    """Return (kind, label, quantity) based only on saved option assignments.

    Use the Designer's canonical mappings, including explicit admin mappings
    and EBMS aliases. A legacy order may contain more than one dormer; do not
    silently reduce those assignments to the Designer's single-choice control.
    """
    quantities = Counter()
    unclassified = Counter()
    for assignment in shed.option_links.select_related("option").all():
        option = assignment.option
        key, _priority = option_mapping(option)
        kind = (key or "").removeprefix("dormer_")
        quantity = assignment.quantity
        if quantity <= 0:
            continue
        if (key or "").startswith("dormer_") and kind in DORMERS:
            quantities[kind] += quantity
        elif "dormer" in option.name.casefold():
            unclassified[option.name] += quantity
    return [
        (kind, label, quantities[kind])
        for kind, (label, _styles) in DORMERS.items()
        if quantities[kind]
    ] + [
        (None, f"Review dormer: {name}", quantity)
        for name, quantity in sorted(unclassified.items())
    ]


def draw_dormer(pdf, rect, shed=None):
    """Fit assigned dormer linework to the configured print rectangle."""
    sample = shed is None or getattr(shed, "pk", None) is None
    selections = (
        [("country", "Sample dormer detail", 1)] if sample else dormer_selections(shed)
    )
    if not selections:
        return

    x, y, width, height = rect
    if width <= 0 or height <= 0:
        return
    pad = min(6, width / 10, height / 10)
    pdf.saveState()
    try:
        clip = pdf.beginPath()
        clip.rect(x, y, width, height)
        pdf.clipPath(clip, stroke=0, fill=0)
        pdf.setStrokeColor(black)
        pdf.setFillColor(black)

        # A legacy order can contain several kinds. Fit all labels and details
        # within the same box without inventing a physical installation layout.
        row_height = (height - 2 * pad) / len(selections)
        for index, (kind, label, quantity) in enumerate(selections):
            bottom = y + height - pad - (index + 1) * row_height
            label = label if quantity == 1 else f"{label} ×{quantity}"
            font_size = min(
                9,
                row_height / 4,
                (width - 2 * pad) / max(stringWidth(label, "Helvetica-Bold", 1), 1),
            )
            inset = min(pad / 2, row_height / 10)
            pdf.setFont("Helvetica-Bold", font_size)
            pdf.drawCentredString(x + width / 2, bottom + inset, label)
            drawing = ARTWORK.get(kind)
            if drawing:
                caption_height = font_size + 2 * inset
                draw_linework(
                    pdf,
                    (
                        x + pad,
                        bottom + caption_height,
                        width - 2 * pad,
                        row_height - caption_height - inset,
                    ),
                    drawing,
                )
    finally:
        pdf.restoreState()

"""Monochrome top-down projection of the Designer's persisted placements."""

from math import isfinite

from reportlab.lib.colors import black
from reportlab.pdfbase.pdfmetrics import stringWidth

# Designer opening widths in feet, keyed by the shared Designer opening IDs.
OPENING_WIDTHS = {
    "win18x27": 1.5,
    "win24x36": 2,
    "win30x36": 2.5,
    "win24x47": 2,
    "single": 3,
    "double5": 5,
    "double6": 6,
    "garage": 9,
}


def wall_point(wall, offset, length, width):
    """Top-view point for a position along a wall.

    ``offset`` is feet from the wall's middle, left to right as seen from outside
    (the Designer's convention). The point is feet from the left gable and feet
    from the front wall.
    """
    return {
        "front": (length / 2 + offset, 0),
        "back": (length / 2 - offset, width),
        "left": (0, width / 2 - offset),
        "right": (length, width / 2 + offset),
    }[wall]


def floorplan_geometry(shed):
    """Return length, width and actual saved features in top-view coordinates.

    Designer's front is the bottom long wall and left gable is at the left.
    Wall positions go through ``convert_placement``, the Designer's own reading of
    a saved placement, so the printed plan and the 3D model cannot disagree.
    Interior items are saved as distances from the left gable and front wall.
    No unsaved or suggested positions are fabricated.
    """
    from .designer_import import convert_placement
    from .designer_option_mapping import OPENINGS, option_mapping

    length, width = float(shed.length), float(shed.width)
    if not all(isfinite(n) and n > 0 for n in (length, width)):
        raise ValueError("Invalid floorplan dimensions")
    features = []
    for placement in shed.floorplan_placements.select_related(
        "option_assignment__option"
    ).all():
        option = placement.option_assignment.option
        name = option.name
        key, _priority = option_mapping(option)
        spec = OPENINGS.get(key)
        opening = spec[1]["type"] if spec else None
        if "window box" in name.lower():
            continue
        if placement.wall in {"front", "back", "left", "right"}:
            position = convert_placement(placement, width, length)
            if position is None:
                continue
            wall = position["wall"]
            x, y = wall_point(wall, position["x"], length, width)
        else:
            wall = "interior"
            x, y = float(placement.pos_y), float(placement.pos_x)
            if not (0 <= x <= length and 0 <= y <= width):
                continue
        kind = (
            "window"
            if opening and opening.startswith("win")
            else "door" if opening else "feature"
        )
        if kind == "feature" and "window" in name.lower():
            kind = "window"
        elif kind == "feature" and "door" in name.lower():
            kind = "door"
        span = OPENING_WIDTHS.get(opening, float(option.floorplan_width_ft or 3))
        depth = float(option.floorplan_depth_ft or 0.5)
        if not all(isfinite(n) and n > 0 for n in (span, depth)):
            continue
        if wall == "interior" and kind != "feature":
            continue
        features.append((wall, x, y, span, depth, kind, name))
    return length, width, features


def draw_floorplan(pdf, rect, shed=None):
    """Fit vector wall/feature linework within a user-defined PDF rectangle."""
    if not shed or not hasattr(shed, "floorplan_placements"):
        # Non-persisted preview sample, clearly labelled.
        geometry = (
            16,
            10,
            [
                ("front", 2.5, 0, 2, 0.5, "window", "Window"),
                ("front", 8, 0, 5, 0.5, "door", "Double door"),
                ("front", 13.5, 0, 2, 0.5, "window", "Window"),
            ],
        )
        sample = True
    else:
        try:
            geometry = floorplan_geometry(shed)
        except (ValueError, TypeError, AttributeError):
            return
        sample = False
    length, width, features = geometry
    x, y, w, h = rect
    pad = min(8, w / 6, h / 6)
    scale = min((w - 2 * pad) / length, (h - 2 * pad) / width)
    if scale <= 0:
        return
    ox, oy = x + (w - length * scale) / 2, y + (h - width * scale) / 2
    pdf.saveState()
    try:
        clip = pdf.beginPath()
        clip.rect(x, y, w, h)
        pdf.clipPath(clip, stroke=0, fill=0)
        pdf.setStrokeColor(black)
        pdf.setFillColor(black)
        pdf.setLineWidth(0.8)

        def point(a, b):
            return ox + a * scale, oy + b * scale

        def local_line(a, b, c, d):
            pdf.line(*point(a, b), *point(c, d))

        walls = {
            "front": (length, lambda t: (t, 0)),
            "back": (length, lambda t: (t, width)),
            "left": (width, lambda t: (0, t)),
            "right": (width, lambda t: (length, t)),
        }
        for wall, (wall_length, locate) in walls.items():
            openings = []
            for side, fx, fy, span, _depth, kind, _name in features:
                if side != wall or kind not in {"door", "window"}:
                    continue
                center = fx if wall in {"front", "back"} else fy
                start, end = max(0, center - span / 2), min(
                    wall_length, center + span / 2
                )
                openings.append((start, end, kind))
            cursor = 0
            for start, end, kind in sorted(openings):
                if start > cursor:
                    local_line(*locate(cursor), *locate(start))
                cursor = max(cursor, end)
                a, b = point(*locate(start)), point(*locate(end))
                tick = min(3, pad / 2)
                if wall in {"front", "back"}:
                    for px, py in (a, b):
                        pdf.line(px, py - tick, px, py + tick)
                    if kind == "window":
                        pdf.rect(
                            a[0], a[1] - tick, b[0] - a[0], 2 * tick, stroke=1, fill=0
                        )
                else:
                    for px, py in (a, b):
                        pdf.line(px - tick, py, px + tick, py)
                    if kind == "window":
                        pdf.rect(
                            a[0] - tick, a[1], 2 * tick, b[1] - a[1], stroke=1, fill=0
                        )
                if kind == "door" and (end - start) * scale >= 20:
                    pdf.setFont("Helvetica", 7)
                    label = f"{end - start:g}'"
                    if wall in {"front", "back"}:
                        pdf.drawCentredString(
                            (a[0] + b[0]) / 2,
                            a[1] + (5 if wall == "front" else -10),
                            label,
                        )
                    else:
                        pdf.drawString(
                            a[0] + (5 if wall == "left" else -16),
                            (a[1] + b[1]) / 2,
                            label,
                        )
            if cursor < wall_length:
                local_line(*locate(cursor), *locate(wall_length))

        for wall, fx, fy, span, depth, kind, name in features:
            if kind != "feature":
                continue
            if wall in {"left", "right"}:
                span, depth = depth, span
            left = min(max(fx - span / 2, 0), max(0, length - span))
            bottom = min(max(fy - depth / 2, 0), max(0, width - depth))
            fw, fh = min(span, length), min(depth, width)
            pdf.rect(*point(left, bottom), fw * scale, fh * scale, stroke=1, fill=0)
            font = min(
                8, max(3, (fw * scale - 2) / max(stringWidth(name, "Helvetica", 1), 1))
            )
            if fh * scale >= font:
                pdf.setFont("Helvetica", font)
                pdf.drawCentredString(
                    *point(left + fw / 2, bottom + fh / 2 - font / scale / 3), name
                )
        if sample:
            pdf.setFont("Helvetica", min(7, pad))
            pdf.drawCentredString(x + w / 2, y + 1, "Sample floorplan")
    finally:
        pdf.restoreState()

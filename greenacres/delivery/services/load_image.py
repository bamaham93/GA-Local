"""Static PNG of the planned trailer, for email and other places without scripts.

Draws the payload of ``build_load_visualization`` from the same viewpoint, with the
same shapes and colors, as the default view of ``static/delivery/load_visualization.js``.
It makes no placement decisions: cargo the plan did not place is named under the
picture, never drawn.
"""

from __future__ import annotations

import math
from io import BytesIO
from pathlib import Path

import reportlab
from PIL import Image, ImageDraw, ImageFont

WIDTH = 1200
SCALE = 2  # drawn large, then reduced, so edges stay smooth
ANGLE, ELEVATION = -0.38, 0.55
DECK_WIDTH = 14
SLAB = 0.5
INK = "#273849"
# front face, side face, top face: the same shades as the interactive view
COLORS = {
    "shed": ("#3581c4", "#21639c", "#91b9db"),
    "shade structure": ("#26a69a", "#167d74", "#8dd4c9"),
    "extra item": ("#e9953e", "#b86d23", "#f8c88e"),
    "shed part": ("#9575cd", "#684c9e", "#c9b6e8"),
}
OTHER = ("#64748b", "#475569", "#a5b4c4")
# ReportLab ships these, so the picture does not depend on the server's fonts.
FONT_DIR = Path(reportlab.__file__).parent / "fonts"


def _font(size, bold=False):
    name = "VeraBd.ttf" if bold else "Vera.ttf"
    return ImageFont.truetype(str(FONT_DIR / name), max(1, int(size * SCALE)))


def _project(x, y, z):
    return (
        x * math.cos(ANGLE) - y * math.sin(ANGLE),
        (x * math.sin(ANGLE) + y * math.cos(ANGLE)) * math.sin(ELEVATION)
        - z * math.cos(ELEVATION),
    )


class _Scene:
    """Collect shapes in feet, then fit them to the picture."""

    def __init__(self):
        self.shapes = []
        self.labels = []

    def polygon(self, points, fill, outline=INK, width=1.6):
        self.shapes.append(
            ("polygon", [_project(*p) for p in points], fill, outline, width)
        )

    def line(self, start, end, fill=INK, width=3.0):
        self.shapes.append(
            ("line", [_project(*start), _project(*end)], fill, None, width)
        )

    def label(self, point, lines, room_ft):
        self.labels.append((_project(*point), lines, room_ft))


def _slab(scene, x1, x2, z, top, side):
    bottom = z - SLAB
    scene.polygon(
        [(x1, 0, bottom), (x1, DECK_WIDTH, bottom), (x1, DECK_WIDTH, z), (x1, 0, z)],
        side,
    )
    scene.polygon(
        [
            (x1, DECK_WIDTH, bottom),
            (x2, DECK_WIDTH, bottom),
            (x2, DECK_WIDTH, z),
            (x1, DECK_WIDTH, z),
        ],
        side,
    )
    scene.polygon(
        [(x1, 0, z), (x2, 0, z), (x2, DECK_WIDTH, z), (x1, DECK_WIDTH, z)], top
    )


def _wheel(scene, x, lower_z):
    radius = min(1.5, lower_z / 2)
    y = DECK_WIDTH + 0.3

    def ring(size):
        return [
            (
                x + size * math.cos(i * math.pi / 12),
                y,
                radius + size * math.sin(i * math.pi / 12),
            )
            for i in range(24)
        ]

    scene.polygon(ring(radius), "#263240")
    scene.polygon(ring(radius * 0.4), "#b8c3cb")


def _cargo(scene, box, x, deck_z, position):
    length, width = box["length"], box["width"] or 8
    y = (DECK_WIDTH - width) / 2
    ground = box.get("ground_height_inches")
    top = float(ground) / 12 if ground is not None else deck_z + 3.6
    front, side, roof = COLORS.get(box["kind"], OTHER)
    x2, y2 = x + length, y + width
    scene.polygon([(x, y, deck_z), (x, y2, deck_z), (x, y2, top), (x, y, top)], side)
    scene.polygon(
        [(x, y2, deck_z), (x2, y2, deck_z), (x2, y2, top), (x, y2, top)], front
    )

    def roof_band(start, size, fill, outline=INK):
        if size > 0:
            scene.polygon(
                [
                    (start, y, top),
                    (start + size, y, top),
                    (start + size, y2, top),
                    (start, y2, top),
                ],
                fill,
                outline,
            )

    front_eaves = box.get("front_eaves_inches", 0) / 12
    rear_eaves = box.get("rear_eaves_inches", 0) / 12
    clamp = box.get("clamp_inches", 0) / 12
    roof_band(x, length, roof)
    roof_band(x - front_eaves, front_eaves, roof)
    roof_band(x2, rear_eaves, roof)
    roof_band(x - front_eaves - clamp, clamp, "#dd6b20", "#9a6700")

    lines = [(f"{position} · {box['label']}", True, 32)]
    if box["kind"] == "shed":
        lines.append((box.get("shed_style", ""), False, 25))
        lines.append((box.get("shed_size", ""), False, 25))
        if box.get("is_kit"):
            lines.append(("KIT", True, 24))
        if box.get("clamps_required"):
            lines.append(("CLAMPS", True, 24))
    else:
        lines.append((box["kind"].capitalize(), False, 25))
    scene.label(
        (x + length / 2, y2, (deck_z + top) / 2),
        [line for line in lines if line[0]],
        length,
    )


def _fit(text, bold, size, room):
    """Shrink to the box, then shorten a long name. Serials stay whole."""
    font = _font(size, bold)
    while size > 15 and font.getlength(text) > room:
        size -= 1
        font = _font(size, bold)
    if font.getlength(text) > room and len(text) > 14:
        while len(text) > 8 and font.getlength(text + "…") > room:
            text = text[:-1]
        text = text.rstrip() + "…"
    return text, font


def _wrap(text, font, room):
    lines, current = [], ""
    for word in text.split():
        trial = f"{current} {word}".strip()
        if current and font.getlength(trial) > room:
            lines.append(current)
            current = word
        else:
            current = trial
    return [*lines, current] if current else lines


def render_load_image(visualization, title) -> bytes:
    """Return PNG bytes for the saved plan. The same plan always gives the same bytes."""
    upper, lower = visualization["decks"]
    upper_z, lower_z = upper["height_inches"] / 12, lower["height_inches"] / 12
    upper_length, rear = upper["length"], upper["length"] + lower["length"]
    scene = _Scene()

    _slab(scene, upper_length, rear, lower_z, "#d9e3e9", "#526776")
    _slab(scene, 0, upper_length, upper_z, "#c7dceb", "#53748b")
    # Fifth-wheel nose, so the front of the trailer is clear even when it is empty.
    nose = (-2.5, DECK_WIDTH / 2, upper_z - SLAB - 0.85)
    for y in (0, DECK_WIDTH):
        scene.line((0, y, upper_z - SLAB), nose)
    scene.line(nose, (nose[0], nose[1], nose[2] - 1.6))

    cargo = []
    for deck, offset, z, prefix in (
        (upper, 0, upper_z, "T"),
        (lower, upper_length, lower_z, "L"),
    ):
        for number, box in enumerate(deck["boxes"], 1):
            cargo.append((box, offset + box["x"], z, f"{prefix}{number}"))
    # Farthest first. The camera looks from the hitch end.
    for box, x, z, position in sorted(
        cargo, key=lambda item: math.sin(ANGLE) * (item[1] + item[0]["length"] / 2)
    ):
        _cargo(scene, box, x, z, position)
    for fraction in (0.30, 0.19):
        _wheel(scene, rear - lower["length"] * fraction, lower_z)

    points = [point for shape in scene.shapes for point in shape[1]]
    captions = [
        (
            _project(upper_length / 2, DECK_WIDTH, upper_z - 2.3),
            f"TOP DECK · {upper_length:g} ft",
        ),
        (
            _project(upper_length + lower["length"] / 2, DECK_WIDTH, lower_z - 2.3),
            f"LOWER DECK · {lower['length']:g} ft",
        ),
    ]
    points += [(x, y + 0.6) for (x, y), _ in captions]
    front_label = (min(p[0] for p in points), captions[0][0][1] + 1.9)
    points.append((front_label[0], front_label[1] + 0.6))
    left, right = min(p[0] for p in points), max(p[0] for p in points)
    high, low = min(p[1] for p in points), max(p[1] for p in points)
    margin = 28 * SCALE
    unit = (WIDTH * SCALE - 2 * margin) / (right - left)
    header = 100 * SCALE
    note_font = _font(23)
    note = ""
    if visualization["unplaced"]:
        note = "NOT PLACED ON THIS PLAN: " + ", ".join(visualization["unplaced"])
    note_lines = _wrap(note, note_font, WIDTH * SCALE - 2 * margin)
    drawing_height = int((low - high) * unit) + 24 * SCALE
    height = header + drawing_height + (len(note_lines) * 32 + 24) * SCALE

    picture = Image.new("RGB", (WIDTH * SCALE, height), "#f8fafb")
    draw = ImageDraw.Draw(picture)

    def place(point):
        return (margin + (point[0] - left) * unit, header + (point[1] - high) * unit)

    for kind, shape, fill, outline, width in scene.shapes:
        shape = [place(point) for point in shape]
        stroke = max(1, round(width * SCALE))
        if kind == "line":
            draw.line(shape, fill=fill, width=stroke)
        else:
            draw.polygon(shape, fill=fill)
            draw.line([*shape, shape[0]], fill=outline, width=stroke, joint="curve")

    for point, lines, room_ft in scene.labels:
        x, y = place(point)
        room = room_ft * math.cos(ANGLE) * unit - 6 * SCALE
        fitted = [_fit(text, bold, size, room) for text, bold, size in lines]
        heights = [font.size * 1.22 for _, font in fitted]
        y -= sum(heights) / 2
        for (text, font), line_height in zip(fitted, heights):
            draw.text(
                (x, y),
                text,
                font=font,
                fill="#10283b",
                anchor="ma",
                stroke_width=3 * SCALE,
                stroke_fill="#ffffff",
            )
            y += line_height

    draw.text((margin, 14 * SCALE), title, font=_font(32, True), fill=INK)
    draw.text(
        (margin, 56 * SCALE),
        "Planned trailer layout. For reference; the driver decides the final loading.",
        font=_font(21),
        fill="#51626f",
    )
    # Below the nose, where cargo can never cover it.
    x, y = place(front_label)
    draw.text(
        (x, y), "FRONT / HITCH", font=_font(22, True), fill="#8b3c16", anchor="lm"
    )
    for point, text in captions:
        draw.text(place(point), text, font=_font(22, True), fill=INK, anchor="mm")
    y = header + drawing_height
    for line in note_lines:
        draw.text((margin, y), line, font=note_font, fill="#9a3412")
        y += 32 * SCALE

    picture = picture.resize((WIDTH, round(height / SCALE)), Image.Resampling.LANCZOS)
    output = BytesIO()
    picture.save(output, format="PNG")
    return output.getvalue()

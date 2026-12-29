"""Printable, read-only loading guide using the planner's geometry."""

from io import BytesIO
from xml.sax.saxutils import escape

from delivery.services.load_pictures import picture_frame
from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.platypus import (
    Flowable,
    Image,
    LongTable,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    TableStyle,
)

PALETTE = {
    "shed": "#5995C4",
    "shade structure": "#65B0A7",
    "extra item": "#E5A762",
    "shed part": "#A997CF",
}
INK = colors.HexColor("#243447")
ESTIMATED_WEIGHT = "Est. 20,000 lbs"  # the same for every load; no weights are recorded


def _measurement(inches):
    feet, remainder = divmod(int(inches), 12)
    return f"{feet}' {remainder}\""


def _positions(visualization):
    return {
        (box["kind"], box["id"]): f"{prefix}{number}"
        for deck, prefix in zip(visualization["decks"], ("T", "L"))
        for number, box in enumerate(deck["boxes"], 1)
    }


def _draw_box_label(canvas, box, cx, cy, width, height, *, plate=False):
    """Fit centered lines within the cargo box, keeping the serial prominent."""
    lines = [(str(box["label"]), "Helvetica-Bold", 10)]
    if box["kind"] == "shed":
        style = box.get("shed_style", "")
        if box.get("is_kit"):
            style = f"{style} (KIT)"
        lines.extend(
            (str(value), "Helvetica", 8)
            for value in (
                style,
                box.get("shed_trim_level"),
                box.get("shed_size"),
                f"Door: {box.get('shed_door_location') or 'not specified'}",
            )
            if value
        )
    if box.get("clamps_required"):
        lines.append(("CLAMPS", "Helvetica", 7))

    # Size each line to its available width, then scale the full stack to
    # the available height. Even a narrow load must not obscure its neighbor.
    fitted = []
    for label, font, preferred_size in lines:
        text_width = canvas.stringWidth(label, font, preferred_size)
        size = preferred_size * min(1, max(width - 4, 1) / max(text_width, 1))
        fitted.append((label, font, size, size + 2))
    total_height = sum(leading for _, _, _, leading in fitted)
    vertical_scale = min(1, max(height - 4, 1) / total_height)
    top = cy + total_height * vertical_scale / 2
    if plate:
        # Over a drawn shed, dark text needs a light background.
        plate_width = (
            max(canvas.stringWidth(text, font, size) for text, font, size, _ in fitted)
            * vertical_scale
            + 5
        )
        plate_height = total_height * vertical_scale + 3
        canvas.saveState()
        canvas.setFillColor(colors.white)
        canvas.setFillAlpha(0.86)
        canvas.roundRect(
            cx - plate_width / 2,
            cy - plate_height / 2 - 1,
            plate_width,
            plate_height,
            2,
            fill=1,
            stroke=0,
        )
        canvas.restoreState()
    canvas.setFillColor(INK)
    for label, font, size, leading in fitted:
        canvas.setFont(font, size * vertical_scale)
        canvas.drawCentredString(cx, top - size * vertical_scale, label)
        top -= leading * vertical_scale


def _feet_scale(visualization, width):
    """Points per foot, shared by the side and top views so they line up."""
    frame = picture_frame(visualization)
    return min((width - 58) / frame["x_to"], 170 / max(frame["height"] - 3, 1))


class TopView(Flowable):
    """The browser's floorplan picture, under the side view at the same scale."""

    def __init__(self, visualization, width, picture):
        super().__init__()
        self.data = visualization
        self.picture = picture
        self.width = width
        self.frame = picture_frame(visualization)
        self.scale = min(
            _feet_scale(visualization, width), 250 / (2 * self.frame["half_width"])
        )
        self.depth = 2 * self.frame["half_width"] * self.scale
        self.height = self.depth + 28

    def draw(self):
        c, scale, frame = self.canv, self.scale, self.frame
        x0, y0 = 30, 14
        length = (frame["x_to"] - frame["x_from"]) * scale
        c.saveState()
        outline = c.beginPath()
        outline.rect(0, y0, self.width, self.depth)
        c.clipPath(outline, stroke=0, fill=0)
        c.drawImage(
            ImageReader(BytesIO(self.picture)),
            x0 + frame["x_from"] * scale,
            y0,
            length,
            self.depth,
        )
        c.restoreState()
        top, lower = self.data["decks"]
        for deck, offset in ((top, 0), (lower, top["length"])):
            for box in deck["boxes"]:
                _draw_box_label(
                    c,
                    box,
                    x0 + (offset + box["x"] + box["length"] / 2) * scale,
                    y0 + self.depth / 2,
                    box["length"] * scale * 0.8,
                    float(box.get("width") or 8) * scale * 0.5,
                    plate=True,
                )
        middle = x0 + (top["length"] + lower["length"]) / 2 * scale
        c.setFillColor(INK)
        c.setFont("Helvetica-Bold", 8)
        c.drawCentredString(middle, y0 + self.depth + 4, "PASSENGER SIDE")
        c.drawCentredString(middle, 3, "DRIVER'S SIDE")
        c.drawString(5, 3, "HITCH / FRONT")
        c.drawRightString(x0 + (frame["x_to"] - 3) * scale, 3, "REAR")


class SideElevation(Flowable):
    """Orthographic side view: one scale for horizontal and vertical feet."""

    def __init__(self, visualization, width, picture=None):
        super().__init__()
        self.data = visualization
        self.picture = picture  # browser-drawn side view covering picture_frame()
        self.width = width
        self.height = 230

    def draw(self):
        c = self.canv
        top, lower = self.data["decks"]
        total = top["length"] + lower["length"]
        farthest = max(total, top["used"], top["length"] + lower["used"])
        boxes = [(deck, box) for deck in self.data["decks"] for box in deck["boxes"]]
        scale = _feet_scale(self.data, self.width)
        x0, y0 = 30, 36

        def point(x, z):
            return x0 + x * scale, y0 + z * scale

        def rect(x, z, length, height, fill):
            c.setFillColor(colors.HexColor(fill))
            c.setStrokeColor(INK)
            c.setLineWidth(0.55)
            c.rect(*point(x, z), length * scale, height * scale, fill=1, stroke=1)

        def line(x1, z1, x2, z2):
            c.line(*point(x1, z1), *point(x2, z2))

        # Ground datum, stepped decks and fifth-wheel nose.
        c.setStrokeColor(colors.HexColor("#A5ADB5"))
        c.setLineWidth(0.5)
        line(-2, 0, farthest, 0)
        if self.picture:
            frame = picture_frame(self.data)
            c.saveState()
            outline = c.beginPath()
            outline.rect(0, y0 - 1, self.width, self.height - y0 + 1)
            c.clipPath(outline, stroke=0, fill=0)
            c.drawImage(
                ImageReader(BytesIO(self.picture)),
                *point(frame["x_from"], 0),
                (frame["x_to"] - frame["x_from"]) * scale,
                frame["height"] * scale,
            )
            c.restoreState()
        for deck, offset, prefix in ((top, 0, "TOP"), (lower, top["length"], "LOWER")):
            z = deck["height_inches"] / 12
            if not self.picture:
                rect(offset, z - 0.5, deck["length"], 0.5, "#8192A0")
            c.setFillColor(INK)
            c.setFont("Helvetica-Bold", 9)
            c.drawCentredString(
                *point(offset + deck["length"] / 2, -1.2),
                f"{prefix} DECK  {deck['length']:g} ft",
            )
        c.setStrokeColor(INK)
        if not self.picture:
            nose = top["height_inches"] / 12
            line(top["length"], lower["height_inches"] / 12, top["length"], nose - 0.5)
            line(0, nose - 0.5, -2, nose - 1.3)
            line(-2, nose - 1.3, -2, nose - 2.5)

        for deck, box in boxes:
            offset = 0 if deck["name"] == "top" else top["length"]
            x, z = offset + box["x"], deck["height_inches"] / 12
            roof = box.get("ground_height_inches", deck["height_inches"] + 43.2) / 12
            length = box["length"]
            if self.picture:
                cx, cy = point(x + length / 2, z + (roof - z) * 0.4)
                _draw_box_label(
                    c,
                    box,
                    cx,
                    cy,
                    length * scale,
                    (roof - z) * scale * 0.75,
                    plate=True,
                )
                continue
            rect(x, z, length, roof - z, PALETTE.get(box["kind"], "#A6B0B9"))
            for start, inches, fill in (
                (
                    x - box["front_eaves_inches"] / 12,
                    box["front_eaves_inches"],
                    "#5995C4",
                ),
                (x + length, box["rear_eaves_inches"], "#5995C4"),
                (
                    x - (box["front_eaves_inches"] + box["clamp_inches"]) / 12,
                    box["clamp_inches"],
                    "#DD872C",
                ),
                (
                    x + length + box["rear_eaves_inches"] / 12,
                    box["margin_inches"],
                    "#EBCE73",
                ),
            ):
                if inches:
                    rect(start, roof - 0.18, inches / 12, 0.18, fill)
            cx, cy = point(x + length / 2, z + (roof - z) / 2)
            _draw_box_label(c, box, cx, cy, length * scale, (roof - z) * scale)

        # Exactly the same ground-height coordinate as the review card.
        high = self.data.get("highest_point")
        if high:
            z = high["height_inches"] / 12
            c.setStrokeColor(INK)
            c.setDash(3, 3)
            line(0, z, farthest, z)
            c.setDash()
            c.setFont("Helvetica-Bold", 8)
            c.setFillColor(INK)
            c.drawRightString(
                *point(farthest, z + 0.4), _measurement(high["height_inches"])
            )
        c.setFillColor(INK)
        c.setFont("Helvetica-Bold", 8)
        c.drawString(5, 6, "HITCH / FRONT")
        c.drawRightString(point(farthest, 0)[0], 6, "REAR")
        for fraction in () if self.picture else (0.30, 0.19):
            radius = min(1.4, lower["height_inches"] / 24)
            c.setFillColor(INK)
            c.circle(
                *point(total - lower["length"] * fraction, radius),
                radius * scale,
                fill=1,
                stroke=0,
            )
            c.setFillColor(colors.HexColor("#C1CCD4"))
            c.circle(
                *point(total - lower["length"] * fraction, radius),
                radius * scale * 0.38,
                fill=1,
                stroke=0,
            )


FACING = {
    "garage door to the rear": "Garage door rear",
    "dormer to the right": "Dormer passenger side",
    "side door to the right": "Side door passenger side",
    "gable door to the rear": "Gable door rear",
}


def _facing(shed):
    """How Green Acres' loading rules turn this shed on the truck."""
    from inventory.shed_geometry import geometry_for_shed

    if shed.is_kit:
        return "—"
    return FACING.get(geometry_for_shed(shed).loading.get("rule"), "Not known")


def cargo_rows(load, visualization):
    """Include direct cargo and cargo linked through host sheds, once per item."""
    from django.db.models import Q
    from inventory.models import ExtraLoadItem, ShadeStructure, Shed, ShedShipmentPart

    positions = _positions(visualization)
    recheck = {
        (box["kind"], box["id"])
        for deck in visualization["decks"]
        for box in deck["boxes"]
        if box.get("clamps_stale")
    }
    sheds = {
        s.pk: s
        for s in load.shed_set.select_related("contained_in_shed").prefetch_related(
            "options"
        )
    }
    frontier = set(sheds)
    while frontier:
        children = (
            Shed.objects.filter(contained_in_shed_id__in=frontier)
            .select_related("contained_in_shed")
            .prefetch_related("options")
        )
        new = {s.pk: s for s in children if s.pk not in sheds}
        sheds.update(new)
        frontier = set(new)
    host_ids = list(sheds)
    structures = (
        ShadeStructure.objects.filter(
            Q(load=load) | Q(contained_in_shed_id__in=host_ids)
        )
        .select_related("contained_in_shed")
        .distinct()
    )
    extra = (
        ExtraLoadItem.objects.filter(Q(load=load) | Q(contained_in_sheds__in=host_ids))
        .prefetch_related("contained_in_sheds")
        .distinct()
    )
    parts = (
        ShedShipmentPart.objects.filter(
            Q(load=load) | Q(contained_in_sheds__in=host_ids)
        )
        .select_related("shed")
        .prefetch_related("contained_in_sheds")
        .distinct()
    )

    rows = []
    for kind, items in (
        ("shed", sheds.values()),
        ("shade structure", structures),
        ("extra item", extra),
        ("shed part", parts),
    ):
        for item in items:
            if kind in {"shed", "shade structure"}:
                hosts = [item.contained_in_shed] if item.contained_in_shed_id else []
            else:
                hosts = list(item.contained_in_sheds.all())
            host_label = ", ".join(str(h.serial or f"Shed {h.pk}") for h in hosts)
            position = positions.get((kind, item.pk))
            if hosts:
                location = f"Inside {host_label}"
            elif position:
                location = position
            elif kind == "extra item" and item.is_received:
                location = "Already received"
            else:
                location = "UNPLACED"
            size = f"{item.width or '?'} x {item.length or '?'}"
            siding = trim = roof = "—"
            customer = getattr(item, "customer_code", None)
            serial = (
                getattr(item, "serial", None)
                or getattr(item, "name", None)
                or f"Item {item.pk}"
            )
            if kind == "shed":
                style = item.get_style_display()
                siding = f"{item.get_siding_color_display()} ({'P' if item.siding_painted else 'V'})"
                trim = item.get_trim_color_display()
                roof = item.get_roofing_color_display()
            elif kind == "shade structure":
                style = item.get_structure_style_display()
            elif kind == "extra item":
                style = item.name
            else:
                style = item.part_name or "Shed part"
                customer = item.shed.customer_code
            if getattr(item, "is_kit", False) or getattr(item, "kit", False):
                style += " (KIT)"
                if item.kit_width or item.kit_length:
                    size += f"; kit {item.kit_width or item.width} x {item.kit_length or item.length}"
            config = (
                (load.item_configs or {}).get(f"shed_{item.pk}", {})
                if kind == "shed"
                else {}
            )
            clamps = (
                (
                    "Required"
                    if config.get("clamps_required")
                    else "No" if "clamps_required" in config else "Review"
                )
                if kind == "shed" and position
                else "—"
            )
            if (kind, item.pk) in recheck:
                clamps += " (recheck)"
            rows.append(
                (
                    location,
                    str(serial),
                    style,
                    size,
                    siding,
                    trim,
                    roof,
                    customer or "—",
                    clamps,
                    _facing(item) if kind == "shed" and position else "—",
                )
            )

    def order(row):
        location = row[0]
        if location[:1] in {"T", "L"} and location[1:].isdigit():
            return (0 if location[0] == "T" else 1, int(location[1:]), row[1])
        return (2 if location.startswith("Inside ") else 3, 0, row[1])

    # The planner's T1/L1 identifiers preserve hitch-to-rear ordering, but
    # the printed manifest uses the actual deck names and serial numbers.
    result = []
    for row in sorted(rows, key=order):
        location = row[0]
        if location[:1] in {"T", "L"} and location[1:].isdigit():
            location = "Top deck" if location[0] == "T" else "Lower deck"
        result.append((location, *row[1:]))
    return result


def build_loading_guide(
    load, visualization, widest, length, delivery, *, pictures=None
):
    """Return a seekable ReportLab PDF. Large manifests expand onto extra pages.

    ``pictures`` holds the browser's ``guide``, ``side`` and ``top`` pictures of this
    same plan. The first goes above the manifest, the others on a page of their own.
    Without them the schematic side view goes above the manifest.
    """
    from django.utils import timezone

    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(letter),
        topMargin=24,
        bottomMargin=24,
        leftMargin=24,
        rightMargin=24,
        title=f"Load {load.year}-{load.load_number}",
    )
    small = ParagraphStyle(
        "Cell",
        fontName="Helvetica",
        fontSize=8,
        leading=10,
        textColor=INK,
        splitLongWords=True,
    )
    header = ParagraphStyle(
        "Header", parent=small, fontName="Helvetica-Bold", textColor=colors.white
    )
    title = ParagraphStyle(
        "Title", parent=small, fontName="Helvetica-Bold", fontSize=20, leading=24
    )
    meta = ParagraphStyle("Meta", parent=small, fontSize=10, leading=13)
    notice = ParagraphStyle(
        "Notice",
        parent=small,
        fontName="Helvetica-Bold",
        fontSize=9,
        leading=11,
        textColor=colors.HexColor("#8B3C16"),
    )

    def para(value, style=small):
        return Paragraph(escape(str(value)), style)

    high = visualization.get("highest_point")
    arrival_label = "Received" if load.received_date else "Est. delivery"
    story = [
        para(f"Load {load.year}-{load.load_number}", title),
        para(
            f"Nominal cargo: {length} ft long / {widest} ft wide  •  {arrival_label}: "
            f"{delivery.strftime('%b %d, %Y') if delivery else 'TBD'}",
            meta,
        ),
        para(
            f"Trailer: {(load.item_configs or {}).get('_trailer', {}).get('name', 'Standard fifth wheel')}"
            + (
                f"  •  Highest estimated shed: {high['label']} — {_measurement(high['height_inches'])} above ground"
                if high
                else ""
            ),
            meta,
        ),
        para(f"Weight: {ESTIMATED_WEIGHT}", meta),
        Spacer(1, 5),
    ]
    width = doc.width - 12
    side = SideElevation(
        visualization, width, picture=pictures["side"] if pictures else None
    )
    key = "Cargo listed front to rear within each deck. P = painted; V = vinyl."
    if not pictures:
        key += (
            " Schematic drawing: the shed shapes were not drawn. "
            "Non-shed heights are schematic."
        )
    notes = [para(key), Spacer(1, 5)]
    for alert in visualization["height_alerts"]:
        notes.append(
            para(
                f"{alert['label']}: {alert['item_label']} — {alert['message']}", notice
            )
        )
    for alert in visualization["overhang_alerts"]:
        notes.append(
            para(
                f"Overhang: {alert['item_label']} — {_measurement(alert['overhang_inches'])}",
                notice,
            )
        )
    if visualization["unplaced"]:
        notes.append(para("Unplaced: " + ", ".join(visualization["unplaced"]), notice))

    headings = (
        "Location",
        "Serial / ID",
        "Style / item",
        "Size (ft)",
        "Siding",
        "Trim",
        "Roof",
        "Customer ID",
        "Clamps",
        "Facing",
    )
    rows = cargo_rows(load, visualization)
    table = LongTable(
        [[para(h, header) for h in headings]]
        + [[para(v) for v in row] for row in rows],
        colWidths=[62, 72, 108, 66, 84, 70, 74, 62, 54, 88],
        repeatRows=1,
        hAlign="LEFT",
    )
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), INK),
                (
                    "ROWBACKGROUNDS",
                    (0, 1),
                    (-1, -1),
                    [colors.white, colors.HexColor("#EEF2F5")],
                ),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LINEBELOW", (0, 0), (-1, 0), 0.5, INK),
            ]
        )
    )
    if pictures:
        # Keep the manifest on the first page when it fits under a readable picture.
        used = sum(part.wrap(doc.width, doc.height)[1] for part in [*story, *notes])
        used += table.wrap(doc.width, doc.height)[1]
        across, down = ImageReader(BytesIO(pictures["guide"])).getSize()
        room = min(max(doc.height - 12 - used, 190), 330)
        fitted = min(width / across, room / down)
        drawing = Image(
            BytesIO(pictures["guide"]), width=across * fitted, height=down * fitted
        )
        story += [drawing, *notes, table, PageBreak(), side]
        story += [
            para(
                "Side view from the driver's side. Drawn shed shapes are standard "
                "sizes; the dashed line is the planned highest point. "
                "Non-shed heights are schematic."
            ),
            Spacer(1, 8),
            TopView(visualization, width, pictures["top"]),
        ]
    else:
        story += [side, *notes, table]
    generated = timezone.localtime().strftime("%b %d, %Y %I:%M %p")

    def footer(canvas, document):
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(INK)
        canvas.drawString(
            24, 12, f"Load {load.year}-{load.load_number}  •  Generated {generated}"
        )
        canvas.drawRightString(document.pagesize[0] - 24, 12, f"Page {document.page}")

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    buffer.seek(0)
    return buffer

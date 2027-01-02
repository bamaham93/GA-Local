"""CrossCut's construction record, laid out like an EBMS invoice (issue #686).

This is a verification view of saved data. It is not an invoice, it needs no
imported invoice, and it never fills a gap with a likely value.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field

from django.urls import reverse
from inventory.custom_paint import PAINT_COMPONENTS, paint_identification
from inventory.designer_import import convert_placement, shed_preview
from inventory.designer_option_mapping import OPENINGS, SETTINGS, option_mapping
from inventory.shed_geometry import geometry_for_shed

STOCK_CODE = "GAGA"
WALL_NAMES = {
    "front": "front wall",
    "back": "back wall",
    "left": "left gable",
    "right": "right gable",
}

# How a feature has to be represented before the shed can be built from it.
PLACED = "placed"  # needs its own saved position
ATTACHED = "attached"  # belongs to another feature, such as a window
STANDARD = "standard"  # goes in a standard position
WHOLE_SHED = "whole_shed"  # a material or upgrade with no position
MANUAL = "manual"  # CrossCut has no rule; a person decides
PLACEMENT_LABELS = {
    ATTACHED: "Goes with another feature",
    STANDARD: "Standard position",
    WHOLE_SHED: "Applies to the whole shed",
    MANUAL: "No placement rule",
}


@dataclass
class SpecLine:
    key: str
    quantity: int
    item_id: str
    title: str
    details: list[str] = field(default_factory=list)
    placement: str = WHOLE_SHED
    required: int = 0
    placed: int = 0
    where: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    edit_url: str = ""

    @property
    def missing(self):
        return max(0, self.required - self.placed)

    @property
    def placement_label(self):
        return PLACEMENT_LABELS.get(self.placement, "")


def is_stock(shed):
    return (shed.customer_code or "").strip().upper() == STOCK_CODE


def placement_rule(option):
    """Which options need a position. Decided by catalog mapping, never by name alone."""
    code = (option.code or "").strip().upper()
    key, _ = option_mapping(option)
    if code == "SOWB" or (not code and "window box" in option.name.lower()):
        return ATTACHED
    if key in OPENINGS or option.is_locatable:
        return PLACED
    if key in SETTINGS:
        setting = SETTINGS[key][1]
        if setting in {"shutters", "windowTrim"} or setting.startswith("garageDoor."):
            return ATTACHED
        if setting == "dormer" or setting.startswith("vents."):
            return STANDARD
        if setting == "interior":
            return MANUAL
        return WHOLE_SHED
    return MANUAL


def _feet(value):
    inches = round(value * 12)
    feet, rest = divmod(inches, 12)
    return f"{feet}' {rest}\"" if rest else f"{feet}'"


def _position_text(position, width, length):
    wall = position["wall"]
    run = length if wall in {"front", "back"} else width
    from_left = position["x"] + run / 2
    return f"{WALL_NAMES[wall]}, center {_feet(from_left)} from its left corner"


def _placements(assignment, width, length):
    """(count of usable saved positions, where they are, count that cannot be read)."""
    where, unreadable = [], 0
    for placement in assignment.floorplan_placements.all():
        if placement.placement_index > assignment.quantity:
            continue
        if placement.wall in {"front", "back", "left", "right"}:
            position = convert_placement(placement, width, length)
            if position is None:
                unreadable += 1
            else:
                where.append(_position_text(position, width, length))
        elif 0 <= placement.pos_x <= width and 0 <= placement.pos_y <= length:
            where.append(
                f"inside, {_feet(placement.pos_y)} from the left gable and "
                f"{_feet(placement.pos_x)} from the front wall"
            )
        else:
            unreadable += 1
    return len(where), where, unreadable


def color_name(shed, field_name):
    value = getattr(shed, field_name)
    if value == "custom":
        return paint_identification(shed, field_name.removesuffix("_color"))
    if not value:
        return ""
    return str(getattr(shed, f"get_{field_name}_display")()).strip()


def _base_line(shed, geometry):
    style = shed._get_FIELD_display(shed._meta.get_field("style"))
    trim_level = "New England Deluxe" if shed.NED else "Signature"
    details = [f"Trim level: {trim_level}"]
    siding = "Painted" if shed.siding_painted else "Vinyl"
    if shed.siding_painted and shed.lp_smart_siding:
        siding += ", LP SmartSide"
    details.append(
        f"Siding: {siding}, {color_name(shed, 'siding_color') or 'COLOR NOT SET'}"
    )
    details.append(f"Trim color: {color_name(shed, 'trim_color') or 'NOT SET'}")
    for label, name in (
        ("Window trim color", "window_trim_color"),
        ("Window grid color", "window_grid_color"),
        ("Shutter color", "shutter_color"),
    ):
        if value := color_name(shed, name):
            details.append(f"{label}: {value}")
    details.append(f"Door color: {color_name(shed, 'door_color') or 'not specified'}")
    details.append(f"Roof: {color_name(shed, 'roofing_color') or 'NOT SET'}")
    details.append(
        f"Door location: {shed.get_door_location_display() or 'not specified'}"
    )
    if geometry.walls:
        front, back = geometry.walls["front"].value, geometry.walls["back"].value
        height = _feet(front)
        if abs(front - back) > 0.01:
            height = f"{_feet(front)} front, {_feet(back)} back"
        details.append(
            f"Sidewall height: {height} (CrossCut standard, check the invoice)"
        )
    if geometry.roof and (pitch := geometry.roof["pitch"]):
        details.append(
            f"Roof pitch: {pitch:.3g}/12 (CrossCut standard, check the invoice)"
        )
    return SpecLine(
        key="base",
        quantity=1,
        item_id=shed.invoice_code(),
        title=f"{shed.width} x {shed.length} {style} shed",
        details=details,
        edit_url=reverse("edit_shed", args=[shed.pk]),
    )


def _option_line(assignment, width, length):
    option = assignment.option
    rule = placement_rule(option)
    line = SpecLine(
        key=f"option-{assignment.pk}",
        quantity=assignment.quantity,
        item_id=(option.code or "").strip(),
        title=option.name,
        placement=rule,
        edit_url=reverse("edit_shed", args=[assignment.shed_id]),
    )
    if assignment.color:
        line.details.append(f"Color: {assignment.get_color_display()}")
    if assignment.window_grid_color:
        line.details.append(f"Grid color: {assignment.get_window_grid_color_display()}")
    if assignment.note:
        line.details.append(assignment.note)
    if not line.item_id:
        line.flags.append("No EBMS code in the option catalog")
    if rule == PLACED:
        line.required = assignment.quantity
        line.placed, line.where, unreadable = _placements(assignment, width, length)
        line.edit_url = reverse("designer_open", args=[assignment.shed_id])
        if unreadable:
            line.flags.append(f"{unreadable} saved position(s) cannot be used")
    return line


def build_order_spec(shed):
    """Every line a reviewer should find on, or expect from, the invoice."""
    geometry = geometry_for_shed(shed)
    try:
        width, length = int(shed.width), int(shed.length)
    except (TypeError, ValueError):
        width = length = 0
    assignments = (
        shed.option_links.select_related("option")
        .prefetch_related("floorplan_placements")
        .order_by("pk")
    )
    lines = [_base_line(shed, geometry)]
    lines += [_option_line(item, width, length) for item in assignments]
    if (shed.notes or "").strip():
        lines.append(
            SpecLine(
                key="notes",
                quantity=1,
                item_id="",
                title="Notes",
                details=shed.notes.strip().splitlines(),
                edit_url=reverse("edit_shed", args=[shed.pk]),
            )
        )
    return lines


def snapshot(lines):
    return [asdict(line) for line in lines]


def spec_fingerprint(shed):
    """Changes only with facts that affect what is built or who it is for.

    Load, deck, driver, dates, stage, store and lot location are left out, so
    replanning a trailer does not undo a finished comparison.
    """
    names = (
        "customer_code",
        "width",
        "length",
        "style",
        "NED",
        "siding_painted",
        "lp_smart_siding",
        "siding_color",
        "trim_color",
        "window_trim_color",
        "shutter_color",
        "door_color",
        "roofing_color",
        "door_location",
        "notes",
        "kit_width",
        "kit_length",
    )
    names += tuple(
        f"{part}_custom_paint_{suffix}"
        for part, _, _ in PAINT_COMPONENTS
        for suffix in ("code", "name")
    )
    facts = {name: getattr(shed, name) or "" for name in names}
    if shed.window_grid_color:
        facts["window_grid_color"] = shed.window_grid_color
    options = [
        [
            item.option_id,
            item.option.code or "",
            item.option.name,
            item.quantity,
            item.color,
            item.window_grid_color,
            item.note,
            sorted(
                [p.placement_index, p.wall, round(p.pos_x, 4), round(p.pos_y, 4)]
                for p in item.floorplan_placements.all()
            ),
        ]
        for item in shed.option_links.select_related("option")
        .prefetch_related("floorplan_placements")
        .order_by("option_id")
    ]
    data = json.dumps([facts, options], sort_keys=True, default=str)
    return hashlib.sha256(data.encode()).hexdigest()


def preview_exceptions(shed):
    try:
        return shed_preview(shed)["exceptions"]
    except (TypeError, ValueError):
        return []

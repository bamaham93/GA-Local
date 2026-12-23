"""One physical description of a shed, independent of any screen (issue #684).

``geometry_from_config`` turns a Designer configuration into plain numbers.
``geometry_for_shed`` does the same for an inventory shed. Both return a
``ShedGeometry`` whose ``as_dict()`` is the versioned contract in
``docs/shed-geometry.md``.

Conventions
- Feet. Heights are above the bottom of the skids.
- Origin is the middle of the footprint. ``x`` runs along the length from the left
  gable (-) to the right gable (+). ``z`` runs across the width from the back wall
  (-) to the front wall (+). ``y`` is up.
- A position along a wall is feet from that wall's middle, left to right as seen
  from outside.

Every size says where it came from. Something nobody recorded is ``unknown`` and is
listed in ``missing``. It is never replaced by zero or by a likely value.

The roof shapes repeat ``roofProfile`` in ``static/shed_designer/shed.js`` until the
Designer reads this contract (Phase 2). ``e2e_tests/test_shed_geometry_parity.py``
fails if the two ever differ.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from django.conf import settings as django_settings

CONTRACT_VERSION = 1

MEASURED = "measured"  # recorded for this serial number
CATALOG = "catalog"  # published manufacturer or product size
CALCULATED = "calculated"  # worked out from the other values here
ESTIMATE = "estimate"  # the Designer's drawing value, not confirmed by anyone
UNKNOWN = "unknown"

FLOOR_HEIGHT = 8.625 / 12  # skid bottom to inside floor
ROOF_THICKNESS = 0.22
OVERHANG = 0.5
QUAKER_FRONT_OVERHANG = 1.25
PORCH_DEPTH = 4
TRIM_BOARD = 0.1
WINDOW_SILL = 40 / 12  # above the inside floor
RIDGE_VENT_HEIGHT = 0.14
WALL_DEFAULT = 6.5
GARAGE_MIN_WALL = 88 / 12  # 7'4", confirmed by Green Acres, December 2026

# Designer style ID -> roof shape, as in static/shed_designer/data.js.
PROFILES = {
    "monterey": "monterey",
    "cape-cod": "cape",
    "a-frame": "gable",
    "classic": "classic",
    "provincial": "hip",
    "quaker": "quaker",
    "dutch-barn": "gambrel",
    "mini-barn": "barn",
    "a-frame-garage": "gable",
    "cape-cod-garage": "cape",
    "dutch-barn-garage": "gambrel",
    "double-wide-garage": "low",
    "classic-garage": "classic",
    "studio": "lean",
}
STYLE_WALLS = {
    "mini-barn": (4.0, 4.0),
    "quaker": (7.0, 6.0),
    "monterey": (6.5, 7.75),
    "studio": (None, 6.0),
    **{
        style: (GARAGE_MIN_WALL, GARAGE_MIN_WALL)
        for style in PROFILES
        if style.endswith("-garage")
    },
    "classic-garage": (76 / 12, 76 / 12),  # checked on a 12 ft wide one, December 2026
}
HIP_PITCH = 6 / 12
GAMBREL_RISE = ((8, 30.7), (10, 36.7), (12, 39.7))  # feet wide, inches of rise
# Clear opening sizes in feet, as in static/shed_designer/openings.js.
OPENING_SIZES = {
    "win18x27": ("window", 1.5, 2.25),
    "win18x36": ("window", 1.5, 3.0),
    "win24x36": ("window", 2.0, 3.0),
    "win30x36": ("window", 2.5, 3.0),
    "win24x47": ("window", 2.0, 47 / 12),
    "single": ("door", 3.0, 6.0),
    "double5": ("door", 5.0, 6.0),
    "double6": ("door", 6.0, 6.0),
    "garage": ("garage", 9.0, 7.0),
}
PREHUNG_HEIGHT = {"ph76": 76 / 12, "ph80": 80 / 12}
CUPOLA_SIZE = {"medium": 21 / 12, "large": 25 / 12}
WALLS = ("front", "back", "left", "right")


@dataclass(frozen=True)
class Measure:
    value: float | None
    basis: str
    source: str = ""
    # Known plus-or-minus in feet. None means nobody has stated one.
    tolerance: float | None = None


@dataclass
class ShedGeometry:
    source: dict[str, Any]
    length: Measure
    width: Measure
    floor_height: Measure
    walls: dict[str, Measure] = field(default_factory=dict)
    roof: dict[str, Any] | None = None
    protrusions: list[dict[str, Any]] = field(default_factory=list)
    openings: list[dict[str, Any]] = field(default_factory=list)
    unplaced: list[dict[str, Any]] = field(default_factory=list)
    interior: list[dict[str, Any]] = field(default_factory=list)
    bounds: dict[str, Measure] = field(default_factory=dict)
    kit: dict[str, Any] | None = None
    missing: list[str] = field(default_factory=list)
    version: int = CONTRACT_VERSION

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def wall_length(wall, length, width):
    return length if wall in {"front", "back"} else width


def wall_to_plan(wall, offset, length, width):
    """Position along a wall -> (x, z) in this module's axes."""
    return {
        "front": (offset, width / 2),
        "back": (-offset, -width / 2),
        "left": (-length / 2, offset),
        "right": (length / 2, -offset),
    }[wall]


def plan_to_trailer(x, z, *, length, front_of_shed, center_line=0.0, start=0.0):
    """Place a shed point on a trailer.

    ``front_of_shed`` is the gable nearest the hitch, ``left`` or ``right``. It is
    required because CrossCut does not record it yet. The result is feet behind the
    start of the deck and feet to the driver's right of the center line.
    """
    if front_of_shed == "left":
        return start + x + length / 2, center_line - z
    if front_of_shed == "right":
        return start + length / 2 - x, center_line + z
    raise ValueError("Say which gable faces the hitch: left or right.")


def _wall_settings():
    """The Designer's optional shared settings file wins over the built-in heights."""
    path = Path(django_settings.BASE_DIR) / "static/shed_designer/settings.json"
    try:
        loaded = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _height(value):
    ok = isinstance(value, (int, float)) and not isinstance(value, bool)
    return float(value) if ok and 3 <= value <= 14 else None


def wall_heights(style, width, *, has_garage=False, wall_raise_inches=0, settings=None):
    """Front and back wall heights above the inside floor, or None for a new style."""
    if style not in PROFILES:
        return None
    settings = _wall_settings() if settings is None else settings
    saved = (settings.get("styleWalls") or {}).get(style) or {}
    front, back = STYLE_WALLS.get(style, (None, None))
    standard = _height(settings.get("wallDefault")) or WALL_DEFAULT
    front = _height(saved.get("front")) or front or standard
    back = _height(saved.get("back")) or back or standard
    # Garage styles always have a garage door; their own height allows for it.
    if has_garage and not style.endswith("-garage"):
        minimum = _height(settings.get("garageMinWall")) or GARAGE_MIN_WALL
        front, back = max(front, minimum), max(back, minimum)
    if style == "studio":
        front = back + width * 3 / 12
    extra = (wall_raise_inches or 0) / 12
    return front + extra, back + extra


def gambrel_rise(width):
    """Barn roof height above the walls, from the 2024 catalog peaks. See shed.js."""
    points = GAMBREL_RISE
    i = next((n for n, (w, _) in enumerate(points) if width <= w), len(points) - 1)
    (w1, r1), (w2, r2) = points[max(1, i) - 1], points[max(1, i)]
    return (r1 + (r2 - r1) * (width - w1) / (w2 - w1)) / 12


def roof_profile(profile, width, back, front):
    """Roof underside as (z, height) from the back wall to the front wall."""
    half = width / 2
    if profile in {"monterey", "quaker"}:
        pitch = 7 / 12 if profile == "quaker" else 6 / 12
        ridge = max(-half * 0.8, min(half * 0.8, (front - back) / (2 * pitch)))
        return [(-half, back), (ridge, back + pitch * (ridge + half)), (half, front)]
    if profile == "lean":
        return [(-half, back), (half, front)]
    if profile == "hip":
        return [(-half, front), (half, front)]
    h = front
    if profile in {"gambrel", "barn"}:
        rise = gambrel_rise(width)
        inset = width * (0.17 if profile == "gambrel" else 0.2)
        knee = rise * 0.73
        points = [
            (-half, h),
            (-half + inset, h + knee),
            (0.0, h + rise),
            (half - inset, h + knee),
            (half, h),
        ]
    else:
        pitch = {"cape": 6 / 12, "classic": 8 / 12, "low": 3 / 12, "gable": 5 / 12}[
            profile
        ]
        points = [(-half, h), (0.0, h + half * pitch), (half, h)]
    points[0] = (-half, min(back, points[1][1] - 0.1))
    return points


def _roof(profile, style, width, length, back, front, porch):
    """Outer roof surface, eaves and ridges, all above the skid bottoms."""
    left_overhang = OVERHANG + (PORCH_DEPTH if porch else 0)
    if profile == "hip":
        wall_top = FLOOR_HEIGHT + front
        deck = ROOF_THICKNESS * math.hypot(1, HIP_PITCH)
        eave = wall_top - OVERHANG * HIP_PITCH + deck
        half_width = width / 2 + OVERHANG
        half_length = (length + (PORCH_DEPTH if porch else 0)) / 2 + OVERHANG
        run = min(half_width, half_length)
        ridge = eave + run * HIP_PITCH
        surface = [(-half_width, eave), (0.0, ridge), (half_width, eave)]
        center = -(PORCH_DEPTH if porch else 0) / 2
        ridges = [
            {
                "z": 0.0,
                "height": ridge,
                "x_from": center - max(0, half_length - run),
                "x_to": center + max(0, half_length - run),
            }
        ]
        pitches = [HIP_PITCH, HIP_PITCH]
        overhang = {"front": OVERHANG, "back": OVERHANG}
        underside = {"front": eave - deck, "back": eave - deck}
    else:
        points = [
            (z, y + FLOOR_HEIGHT) for z, y in roof_profile(profile, width, back, front)
        ]
        slopes = [
            (y2 - y1) / (z2 - z1) for (z1, y1), (z2, y2) in zip(points, points[1:])
        ]
        # The Designer measures the standard overhang along the slope.
        back_out = OVERHANG / math.hypot(1, slopes[0])
        front_out = (
            QUAKER_FRONT_OVERHANG
            if style == "quaker"
            else OVERHANG / math.hypot(1, slopes[-1])
        )
        start = (points[0][0] - back_out, points[0][1] - slopes[0] * back_out)
        end = (points[-1][0] + front_out, points[-1][1] + slopes[-1] * front_out)
        lift = [ROOF_THICKNESS * math.hypot(1, slope) for slope in slopes]
        surface = [(start[0], start[1] + lift[0])]
        for i in range(1, len(slopes)):
            z, y = points[i]
            before, after = slopes[i - 1], slopes[i]
            # Where the two raised slopes meet.
            shift = (lift[i] - lift[i - 1]) / (before - after) if before != after else 0
            surface.append((z + shift, y + lift[i - 1] + before * shift))
        surface.append((end[0], end[1] + lift[-1]))
        top = max(height for _, height in surface)
        ridges = [
            {
                "z": z,
                "height": height,
                "x_from": -length / 2 - left_overhang,
                "x_to": length / 2 + OVERHANG,
            }
            for z, height in surface
            if abs(height - top) < 1e-9
        ]
        pitches = [abs(slope) for slope in slopes]
        overhang = {"front": front_out, "back": back_out}
        underside = {"front": end[1], "back": start[1]}
    return {
        "profile": profile,
        "basis": ESTIMATE,
        "source": "Designer roof shape; confirm against Lantz drawings",
        "pitches": pitches,
        "surface": surface,
        "ridges": ridges,
        "overhang": {**overhang, "left": left_overhang, "right": OVERHANG},
        "eave_underside": underside,
        "thickness": ROOF_THICKNESS,
    }


def _opening(wall, item, length):
    kind, width, height = OPENING_SIZES[item["type"]]
    if kind == "garage":
        width = min(width, length - 2)
    if item.get("finish") == "fiberglass":
        height = PREHUNG_HEIGHT.get(item.get("hung"), height)
    return {
        "type": item["type"],
        "kind": kind,
        "wall": wall,
        "offset": item.get("x"),
        "width": width,
        "height": height,
        "bottom": FLOOR_HEIGHT + (WINDOW_SILL if kind == "window" else 0),
        "basis": CATALOG,
        # The Designer's door swing is a drawing convention, not a recorded choice.
        "swing": UNKNOWN if kind == "door" else None,
        "assignment_id": item.get("assignment_id"),
        "index": item.get("index"),
    }


def _number(value):
    ok = isinstance(value, (int, float)) and not isinstance(value, bool)
    return float(value) if ok and math.isfinite(value) and value > 0 else None


def geometry_from_config(config: Mapping[str, Any], *, source=None) -> ShedGeometry:
    """Build geometry from a Designer configuration. The same input gives the same output."""
    length, width = _number(config.get("length")), _number(config.get("width"))
    geometry = ShedGeometry(
        source=dict(source or {"kind": "design"}),
        length=Measure(length, CATALOG if length else UNKNOWN, "Nominal size"),
        width=Measure(width, CATALOG if width else UNKNOWN, "Nominal size"),
        floor_height=Measure(FLOOR_HEIGHT, ESTIMATE, "Designer skid and floor depth"),
    )
    if not length or not width:
        geometry.missing.append("length and width")
        return geometry

    walls = config.get("walls") or {}
    placed = [
        (wall, item)
        for wall in WALLS
        for item in walls.get(wall) or []
        if item.get("type") in OPENING_SIZES
    ]
    geometry.openings = [
        _opening(wall, item, wall_length(wall, length, width)) for wall, item in placed
    ]
    for entry in config.get("unplaced") or []:
        item = entry.get("opening") if isinstance(entry, Mapping) else None
        if item and item.get("type") in OPENING_SIZES:
            geometry.unplaced.append(
                {**_opening(None, {**item, "x": None}, length), "reason": "not placed"}
            )
    geometry.interior = [
        {"type": value, "position": UNKNOWN}
        for value in dict.fromkeys(config.get("interior") or [])
    ]

    style = config.get("style")
    profile = PROFILES.get(style)
    raise_inches = config.get("wallRaise") or 0
    has_garage = any(item["kind"] == "garage" for item in geometry.openings)
    heights = wall_heights(
        style, width, has_garage=has_garage, wall_raise_inches=raise_inches
    )
    if profile is None or heights is None:
        geometry.missing.append("roof shape and wall heights for this style")
        return geometry
    front, back = heights
    detail = "Designer wall height settings"
    if raise_inches:
        detail += f" plus {raise_inches} in raise"
    geometry.walls = {
        "front": Measure(front, CATALOG, detail),
        "back": Measure(back, CATALOG, detail),
    }
    porch = bool(config.get("porch"))
    roof = _roof(profile, style, width, length, back, front, porch)
    roof["material"] = config.get("roof")
    if roof["material"] is None:
        geometry.missing.append("roof material")
    geometry.roof = roof

    top = max(height for _, height in roof["surface"])
    vents = config.get("vents") or {}
    has_ridge = profile != "lean"
    if has_ridge and vents.get("ridge"):
        geometry.protrusions.append(
            {"type": "ridge vent", "top": top + RIDGE_VENT_HEIGHT, "basis": ESTIMATE}
        )
    cupola = CUPOLA_SIZE.get(vents.get("cupola"))
    if has_ridge and cupola:
        geometry.protrusions.append(
            {
                "type": f"{vents['cupola']} cupola",
                "top": top + 1.64 * cupola + 0.11,
                "base_width": cupola,
                "ships_loose": True,
                "basis": ESTIMATE,
            }
        )
    if (dormer := config.get("dormer")) and dormer != "none":
        geometry.protrusions.append(
            {"type": f"{dormer} dormer", "top": None, "basis": UNKNOWN}
        )
        geometry.missing.append("dormer dimensions")
    if porch:
        geometry.protrusions.append(
            {"type": "porch", "wall": "left", "depth": PORCH_DEPTH, "basis": ESTIMATE}
        )

    # Cupolas are fitted on site, so they do not count toward the shipping height.
    tops = [
        item["top"]
        for item in geometry.protrusions
        if item.get("top") and not item.get("ships_loose")
    ]
    overhang = roof["overhang"]

    def edge(pitch):
        # The roof deck is cut square, so a steep one reaches past the trim board.
        return max(TRIM_BOARD, ROOF_THICKNESS * pitch / math.hypot(1, pitch))

    edges = edge(roof["pitches"][0]) + edge(roof["pitches"][-1])
    eaves = "Nominal size, drawn overhangs and trim boards"
    geometry.bounds = {
        "length": Measure(
            length + overhang["left"] + overhang["right"] + 2 * TRIM_BOARD,
            ESTIMATE,
            eaves,
        ),
        "width": Measure(
            width + overhang["front"] + overhang["back"] + edges,
            ESTIMATE,
            eaves,
        ),
        "height": Measure(
            max([top, *tops]), ESTIMATE, "Floor, wall height, roof shape and vents"
        ),
    }
    return geometry


def config_from_shed(shed) -> dict[str, Any]:
    """Read inventory options into the same shape the Designer saves."""
    from .designer_import import shed_preview

    preview = shed_preview(shed)
    config = {**preview["configuration"], "vents": {}, "interior": [], "unplaced": []}
    for option in preview["options"]:
        setting = option["setting"]
        if setting and option["quantity"]:
            key, value = setting["key"], setting["value"]
            if key == "interior":
                config["interior"].append(value)
            elif key.startswith("vents."):
                config["vents"][key.removeprefix("vents.")] = value
            elif key in {"wallRaise", "dormer", "porch"}:
                config[key] = value
        if option["designer_type"]:
            opening = option.get("opening_details") or {"type": option["designer_type"]}
            config["unplaced"] += [
                {
                    "opening": {
                        **opening,
                        "assignment_id": option["assignment_id"],
                        "index": occurrence["index"],
                    }
                }
                for occurrence in option["occurrences"]
                if occurrence["placement"] is None
            ]
    return config


def geometry_for_shed(shed) -> ShedGeometry:
    """Geometry for an inventory shed. Reads only; nothing is saved."""
    source = {"kind": "shed", "shed_id": shed.pk, "serial": shed.serial}
    try:
        config = config_from_shed(shed)
    except (TypeError, ValueError):
        config = {}
    geometry = geometry_from_config(config, source=source)
    override = shed.overall_height_override_inches
    if override is not None:
        geometry.bounds["height"] = Measure(
            override / 12,
            MEASURED,
            shed.height_override_note or "Height entered for this serial",
        )
    if shed.is_kit:
        # A kit travels in pieces, so the finished building is not what is on the deck.
        geometry.kit = {
            "width": _number(_as_float(shed.kit_width)),
            "length": _number(_as_float(shed.kit_length)),
            "height": None,
        }
        geometry.missing.append("packed kit height")
    return geometry


def _as_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None

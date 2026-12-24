"""What the server knows about a shed's size and layout (issue #684).

``geometry_from_config`` reads a Designer configuration and ``geometry_for_shed`` an
inventory shed. Both return a ``ShedGeometry`` whose ``as_dict()`` is the versioned
contract in ``docs/shed-geometry.md``.

The shape of the building (roof lines, dormers, eaves and overall size) is worked out
only in ``static/shed_designer/geometry.js``, in the browser. Do not work it out here:
two copies would drift apart. This module reads the same numbers from
``geometry-spec.js`` and adds what only the server knows, such as saved placements, a
height entered for one serial number, and which way the shed faces on a truck.

Conventions
- Feet. Origin is the middle of the footprint. ``x`` runs along the length from the
  left gable (-) to the right gable (+). ``z`` runs across the width from the back wall
  (-) to the front wall (+).
- A position along a wall is feet from that wall's middle, left to right as seen
  from outside.

Every size says where it came from. Something nobody recorded is ``unknown`` and is
listed in ``missing``. It is never replaced by zero or by a likely value.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from django.conf import settings as django_settings

CONTRACT_VERSION = 3

MEASURED = "measured"  # recorded for this serial number
CATALOG = "catalog"  # published manufacturer or product size
ESTIMATE = "estimate"  # the Designer's drawing value, not confirmed by anyone
UNKNOWN = "unknown"


def _load_spec():
    path = Path(__file__).resolve().parent.parent / "static/shed_designer"
    text = (path / "geometry-spec.js").read_text(encoding="utf-8")
    return json.loads(text.removeprefix("export default").strip())


SPEC = _load_spec()
FLOOR_HEIGHT = SPEC["floorHeight"] / 12  # skid bottom to inside floor
WINDOW_SILL = SPEC["windowSill"] / 12  # above the inside floor
WALL_DEFAULT = SPEC["walls"]["standard"] / 12
GARAGE_MIN_WALL = SPEC["walls"]["garageMinimum"] / 12
STYLES = SPEC["styles"]  # by Designer style ID
ROOFS = SPEC["roofs"]
PROFILES = {style: spec["roof"] for style, spec in STYLES.items()}
# Clear opening sizes in feet.
OPENING_SIZES = {
    key: (item["kind"], item["width"] / 12, item["height"] / 12)
    for key, item in SPEC["openings"].items()
}
PREHUNG_HEIGHT = {key: value / 12 for key, value in SPEC["prehungDoors"].items()}
# Dormers always face the front wall (Green Acres, December 2026).
DORMER_WALL = "front"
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
    openings: list[dict[str, Any]] = field(default_factory=list)
    unplaced: list[dict[str, Any]] = field(default_factory=list)
    interior: list[dict[str, Any]] = field(default_factory=list)
    # Set only when someone entered an overall height for this serial number.
    measured_height: Measure | None = None
    kit: dict[str, Any] | None = None
    loading: dict[str, Any] = field(default_factory=dict)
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

    ``front_of_shed`` is the gable nearest the hitch, ``left`` or ``right``, as given
    by ``loading_direction``. The result is feet behind the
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
    front, back = (
        value / 12 if value else None
        for value in (STYLES[style].get("front"), STYLES[style].get("back"))
    )
    standard = _height(settings.get("wallDefault")) or WALL_DEFAULT
    front = _height(saved.get("front")) or front or standard
    back = _height(saved.get("back")) or back or standard
    # Garage styles always have a garage door; their own height allows for it.
    if has_garage and not STYLES[style].get("garage"):
        minimum = _height(settings.get("garageMinWall")) or GARAGE_MIN_WALL
        front, back = max(front, minimum), max(back, minimum)
    if PROFILES[style] == "lean":
        front = back + width * ROOFS["lean"]["pitch"] / 12
    extra = (wall_raise_inches or 0) / 12
    return front + extra, back + extra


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


def loading_direction(openings, unplaced=(), *, dormer=None):
    """Which gable faces the rear of the truck, by Green Acres' loading rules.

    The first rule that applies decides, in this order:

    1. A garage door goes to the rear.
    2. A dormer goes to the vehicle's right.
    3. A door in a side wall goes to the vehicle's right.
    4. A gable door goes to the rear.

    A rule that points both ways, such as a door in each side, decides nothing and the
    next one is tried. If a door that could change the answer has no recorded wall, the
    direction stays unknown rather than being guessed. ``unmet`` lists later rules that
    the chosen direction cannot also satisfy.
    """

    def walls_with(*kinds):
        return {item["wall"] for item in openings if item["kind"] in kinds}

    # Seen from above with the right gable at the hitch, the front wall is on the right.
    rear_for = {"left": "left", "right": "right"}
    right_for = {"front": "left", "back": "right"}
    unplaced_kinds = {item["kind"] for item in unplaced}
    garage = walls_with("garage")
    rules = (
        ("garage door to the rear", garage, rear_for, {"garage"}),
        ("dormer to the right", {DORMER_WALL} if dormer else set(), right_for, set()),
        (
            "side door to the right",
            walls_with("garage", "door"),
            right_for,
            {"garage", "door"},
        ),
        ("gable door to the rear", walls_with("door"), rear_for, {"door"}),
    )
    result = {"rear": None, "front_of_shed": None, "rule": None, "unmet": []}
    for name, walls, direction, needs in rules:
        choices = {direction[wall] for wall in walls if wall in direction}
        if result["rear"]:
            if choices and result["rear"] not in choices:
                result["unmet"].append(name)
        elif not choices and needs & unplaced_kinds:
            result["reason"] = "A door has no recorded wall"
            return result
        elif len(choices) == 1:
            result["rear"] = choices.pop()
            result["front_of_shed"] = {"left": "right", "right": "left"}[result["rear"]]
            result["rule"] = name
    if not result["rear"]:
        result["reason"] = "No loading rule decides the direction"
    return result


def _walls_from_door_location(geometry, door_location):
    """Use the shed's recorded door location for doors with no saved position.

    CrossCut records gable, side or both for every shed, but not which gable or side.
    A side door is taken as the front wall and a gable door as the left gable, which is
    where the Designer puts them. With both, a garage door is taken as the gable one.
    """
    for item in geometry.unplaced:
        if item["kind"] == "garage" and door_location in {"gable", "both"}:
            item["wall"] = "left"
        elif item["kind"] == "door" and door_location in {"gable", "side", "both"}:
            item["wall"] = "left" if door_location == "gable" else "front"
    known = [item for item in geometry.unplaced if item["wall"]]
    return geometry.openings + known, [
        item for item in geometry.unplaced if not item["wall"]
    ]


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

    dormer = config.get("dormer")
    dormer = None if dormer == "none" else dormer
    geometry.loading = loading_direction(
        geometry.openings, geometry.unplaced, dormer=dormer
    )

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
    roof = ROOFS[profile]
    geometry.roof = {
        "shape": profile,
        # None for a barn roof, which has two pitches.
        "pitch": roof.get("pitch"),
        "material": config.get("roof"),
    }
    if geometry.roof["material"] is None:
        geometry.missing.append("roof material")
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
    if geometry.unplaced:
        geometry.loading = loading_direction(
            *_walls_from_door_location(geometry, shed.door_location),
            dormer=None if config.get("dormer") == "none" else config.get("dormer"),
        )
    override = shed.overall_height_override_inches
    if override is not None:
        geometry.measured_height = Measure(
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
        geometry.loading = {
            "rear": None,
            "front_of_shed": None,
            "rule": None,
            "unmet": [],
            "reason": "A kit travels in pieces",
        }
    return geometry


def _as_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None

"""Read-only translation of CrossCut sheds for the 3D Designer.

No guessed replacement is inserted for an unknown catalog value. The preview
reports such values so staff can reconcile them before an editable import.
"""

import hashlib
import json

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from greenacres.designer_colors import (
    PAINT_COLOR_IDS,
    PART_FIELDS,
    ROOF_TYPES,
    SHINGLE_ROOF_IDS,
    VINYL_COLOR_IDS,
    crosscut_color,
)
from inventory.models import Shed

from .designer_option_mapping import OPENINGS, SETTINGS, option_mapping

STYLE_IDS = {
    Shed.Style.MONTEREY: "monterey",
    Shed.Style.CAPE_COD: "cape-cod",
    Shed.Style.A_FRAME: "a-frame",
    Shed.Style.CLASSIC: "classic",
    Shed.Style.PROVINCIAL: "provincial",
    Shed.Style.QUAKER: "quaker",
    Shed.Style.DUTCH_BARN: "dutch-barn",
    Shed.Style.MINI_BARN: "mini-barn",
    Shed.Style.A_FRAME_GARAGE: "a-frame-garage",
    Shed.Style.CAPE_COD_GARAGE: "cape-cod-garage",
    Shed.Style.DUTCH_BARN_GARAGE: "dutch-barn-garage",
    Shed.Style.DOUBLE_WIDE_GARAGE: "double-wide-garage",
    Shed.Style.CLASSIC_GARAGE: "classic-garage",
    Shed.Style.STUDIO: "studio",
}


def _color(shed, field, material, exceptions):
    value = getattr(shed, field)
    if not value:
        return None
    if value == "custom":
        exceptions.append(
            {
                "field": field,
                "value": (
                    shed.get_roofing_color_display()
                    if field == "roofing_color"
                    else value
                ),
                "reason": "Custom color requires review",
            }
        )
        # Keep the choice so that saving back does not lose it.
        return "roof:custom" if field == "roofing_color" else "paint:custom"
    if field == "roofing_color":
        roof_values = {code for code, _ in Shed.RoofingColor.choices}
        allowed = value in roof_values and (
            value in SHINGLE_ROOF_IDS
            if material == "shingles"
            else value not in SHINGLE_ROOF_IDS
        )
        key = "roof"
    else:
        allowed = value in (
            VINYL_COLOR_IDS
            if field == "siding_color" and material == "vinyl"
            else PAINT_COLOR_IDS | VINYL_COLOR_IDS
        )
        key = "paint"
    if not allowed:
        exceptions.append(
            {
                "field": field,
                "value": value,
                "reason": "Color is unavailable for this material",
            }
        )
        return None
    return f"{key}:{value}"


def convert_placement(placement, width, length):
    """Legacy short-end front maps to Designer left gable.

    Designer x increases left-to-right as viewed from outside each wall.
    Legacy X runs left-to-right across width; Y runs front-to-back.
    """
    x, y = placement.pos_x, placement.pos_y
    mapping = {
        "front": ("left", x - width / 2, y == 0),
        "back": ("right", width / 2 - x, y == length),
        "left": ("front", length / 2 - y, x == 0),
        "right": ("back", y - length / 2, x == width),
    }
    wall, offset, edge_matches = mapping.get(placement.wall, (None, None, False))
    if not edge_matches or not 0 <= x <= width or not 0 <= y <= length:
        return None
    return {"wall": wall, "x": offset}


def shed_preview(shed):
    width, length = int(shed.width), int(shed.length)
    exceptions = []
    style = STYLE_IDS.get(shed.style)
    if not style:
        exceptions.append(
            {
                "field": "style",
                "value": shed.get_style_display(),
                "reason": "No matching Designer style",
            }
        )
    siding = "paint" if shed.siding_painted else "vinyl"
    # CrossCut has a roofing color but no separate roof-material field.
    roof = "shingles" if shed.roofing_color in SHINGLE_ROOF_IDS else "metal"
    if shed.roofing_color == "custom":
        roof = None
    colors = {
        "siding": _color(shed, "siding_color", siding, exceptions),
        "trim": _color(shed, "trim_color", siding, exceptions),
        "roof": _color(shed, "roofing_color", roof, exceptions),
        "door": _color(shed, "door_color", siding, exceptions),
        "shutter": _color(shed, "shutter_color", siding, exceptions),
    }
    if not roof:
        exceptions.append(
            {
                "field": "roof",
                "value": shed.get_roofing_color_display(),
                "reason": "Roof material cannot be inferred from a custom color",
            }
        )
    walls = {wall: [] for wall in ("front", "back", "left", "right")}
    options = []
    assignments = shed.option_links.select_related("option").prefetch_related(
        "floorplan_placements"
    )
    for assignment in assignments:
        option = assignment.option
        key, _priority = option_mapping(option)
        spec = OPENINGS.get(key)
        opening = spec[1] if spec else None
        setting = SETTINGS.get(key)
        mapping = "opening" if opening else "setting" if setting else "text"
        entry = {
            "assignment_id": assignment.pk,
            "option_id": option.pk,
            "code": option.code,
            "name": option.name,
            "quantity": assignment.quantity,
            "color": assignment.color,
            "window_grid_color": assignment.window_grid_color,
            "note": assignment.note,
            "mapping": mapping,
            "designer_type": opening["type"] if opening else None,
            "setting": {"key": setting[1], "value": setting[2]} if setting else None,
            "occurrences": [],
        }
        if opening and len(opening) > 1:
            entry["opening_details"] = opening
        placements = {
            p.placement_index: p for p in assignment.floorplan_placements.all()
        }
        for index in range(1, assignment.quantity + 1):
            position = (
                convert_placement(placements[index], width, length)
                if index in placements
                else None
            )
            occurrence = {
                "index": index,
                "placement": position,
                "preferred_wall": (
                    {
                        "front": "left",
                        "back": "right",
                        "left": "front",
                        "right": "back",
                    }.get(placements[index].wall)
                    if index in placements
                    else None
                ),
            }
            entry["occurrences"].append(occurrence)
            if opening and position:
                walls[position["wall"]].append(
                    {
                        **opening,
                        "x": position["x"],
                        "assignment_id": assignment.pk,
                        "index": index,
                    }
                )
            if index in placements and not position:
                exceptions.append(
                    {
                        "field": "placement",
                        "value": f"{option.name} #{index}",
                        "reason": "Invalid or interior legacy position; review placement",
                    }
                )
        if mapping == "text":
            exceptions.append(
                {
                    "field": "option",
                    "value": option.name,
                    "reason": "No verified Designer mapping; retained as text",
                }
            )
        options.append(entry)
    return {
        "source": {"shed_id": shed.pk, "serial": shed.serial, "status": shed.status},
        "configuration": {
            "style": style,
            "source_style": shed.get_style_display(),
            "width": width,
            "length": length,
            "trimLevel": "newengland" if shed.NED else "signature",
            "siding_material": siding,
            "roof": roof,
            "colors": colors,
            "walls": walls,
            "notes": shed.notes or "",
        },
        "options": options,
        "exceptions": exceptions,
        "read_only": True,
    }


def restore_custom_colors(payload, saved):
    """Reuse the saved Designer shades of colors CrossCut still holds as Custom."""
    config = payload["configuration"]
    restored = set()
    for part, value in config["colors"].items():
        if (
            value in ("paint:custom", "roof:custom")
            and crosscut_color(saved, part) == "custom"
        ):
            config["colors"][part] = saved["colors"][part]
            restored.add(PART_FIELDS[part])
    if "roofing_color" in restored and saved.get("roof") in ROOF_TYPES:
        config["roof"] = saved["roof"]
        restored.add("roof")
    payload["exceptions"] = [
        item for item in payload["exceptions"] if item["field"] not in restored
    ]


def apply_saved_design(payload, saved):
    """Keep window treatments and custom shades from the shed's saved design.

    Per-opening treatments carry over only where the inventory still has that same
    opening at that exact valid position.
    """
    if saved and saved.version == 1:
        payload["fallback_configuration"] = saved.configuration
        restore_custom_colors(payload, saved.configuration)


def inventory_signature(shed, preview):
    """Detect inventory edits affecting the Designer without treating a stage change as a design edit."""
    options = sorted(preview["options"], key=lambda option: option["assignment_id"])
    data = [
        preview["configuration"],
        options,
        shed.notes,
        shed.window_trim_color,
        shed.lp_smart_siding,
    ]
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


@login_required
@never_cache
@require_GET
def designer_import_preview(request, shed_id):
    """Staff inspection endpoint; the Designer launch is added in phase 2."""
    shed = get_object_or_404(Shed, pk=shed_id)
    try:
        payload = shed_preview(shed)
    except (TypeError, ValueError):
        return JsonResponse({"error": "Shed dimensions are invalid."}, status=422)
    return JsonResponse(payload)


@login_required
@never_cache
@require_GET
def designer_open(request, shed_id):
    """Open a browser-only working copy; importing never saves the source shed."""
    from greenacres.designer import designer
    from inventory.designer_update import source_binding

    shed = get_object_or_404(Shed, pk=shed_id)
    saved = getattr(shed, "designer_creation", None)
    if saved:
        from django.core.exceptions import PermissionDenied
        from stores.helpers import get_user_stores

        if not get_user_stores(request.user).filter(pk=shed.store_id).exists():
            raise PermissionDenied
    try:
        payload = shed_preview(shed)
    except (TypeError, ValueError, OverflowError):
        return JsonResponse(
            {"error": "Correct the shed dimensions before opening in 3D."}, status=422
        )
    if (
        saved
        and saved.version == 1
        and saved.inventory_signature == inventory_signature(shed, payload)
    ):
        return designer(
            request,
            saved_state={
                **saved.configuration,
                **(
                    {"notes": shed.notes or ""}
                    if shed.notes or "notes" in saved.configuration
                    else {}
                ),
            },
            source=source_binding(request, shed),
        )
    config = payload["configuration"]
    if not config["style"] or not (
        0 < config["width"] <= 100 and 0 < config["length"] <= 100
    ):
        return JsonResponse(
            {
                "error": "Review this shed's style and dimensions before opening in 3D.",
                "preview": payload,
            },
            status=422,
        )
    apply_saved_design(payload, saved)
    return designer(
        request, import_payload=payload, source=source_binding(request, shed)
    )

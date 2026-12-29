"""Floorplan placements in the 3D Designer (issue #616).

The Designer replaces the legacy Floorplan Editor. This module holds what the
editor did that the Designer's own wall view does not:

- ``floorplan_items``: locatable options that have no 3D model (ramps, outlets,
  unmapped doors and windows, interior items). The Designer lists them with a
  wall or interior position so staff can still place them.
- ``designer_layout``: a layout-only save for sheds past To Order. Positions
  change; the shed's design, options and stage do not.
- ``floorplan_route``: the old ``/inventory/sheds/<id>/floorplan/`` URL. It
  opens the shed in the Designer, or the legacy editor when
  ``FLOORPLAN_LEGACY_EDITOR`` is on (rollback) or the shed cannot open in 3D.

Coordinates are stored in the legacy FloorplanPlacement system (feet, origin at
the front-left interior corner, X across the width, Y along the length). The
legacy "front" and "back" walls are the short ends, which the Designer calls the
left and right gables.
"""

import hashlib
import json
import math
from collections import defaultdict
from uuid import uuid4

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from greenacres.designer_colors import crosscut_color

from .designer_import import STYLE_IDS, inventory_signature, shed_preview
from .designer_option_mapping import (
    OPENINGS,
    SETTINGS,
    feature_label,
    opening_keys,
    option_mapping,
    setting_selections,
    window_trim_included,
)
from .models import DesignerCreation, FloorplanPlacement, Shed

WALLS = ("front", "back", "left", "right")
# Legacy rule: doors and windows must sit on a wall.
WALL_ONLY_WORDS = ("door", "window")


def designer_wall_lengths(width, length):
    """Designer front/back are the long sides; left/right are the gables."""
    return {"front": length, "back": length, "left": width, "right": width}


def to_legacy(wall, offset, width, length):
    """Designer wall + center offset -> legacy FloorplanPlacement fields."""
    if not isinstance(offset, (int, float)) or not math.isfinite(offset):
        raise ValueError("Choose a finite position.")
    side, x, y = {
        "front": ("left", 0, length / 2 - offset),
        "back": ("right", width, length / 2 + offset),
        "left": ("front", width / 2 + offset, 0),
        "right": ("back", width / 2 - offset, length),
    }[wall]
    if not (-1e-6 <= x <= width + 1e-6 and -1e-6 <= y <= length + 1e-6):
        raise ValueError("Place every item within its wall.")
    return {
        "wall": side,
        "pos_x": min(max(x, 0), width),
        "pos_y": min(max(y, 0), length),
    }


def from_legacy(placement, width, length):
    """Legacy placement -> panel position, or None if it is not usable."""
    x, y = placement.pos_x, placement.pos_y
    if not (0 <= x <= width and 0 <= y <= length):
        return None
    if placement.wall == "interior" or not placement.wall:
        return {"wall": "interior", "from_left": y, "from_front": x}
    mapping = {
        "front": ("left", x - width / 2, y == 0),
        "back": ("right", width / 2 - x, y == length),
        "left": ("front", length / 2 - y, x == 0),
        "right": ("back", y - length / 2, x == width),
    }
    if placement.wall not in mapping:
        return None
    wall, offset, on_edge = mapping[placement.wall]
    if not on_edge:
        return None
    return {
        "wall": wall,
        "along": offset + designer_wall_lengths(width, length)[wall] / 2,
    }


def _wall_only(name):
    lowered = name.lower()
    return any(word in lowered for word in WALL_ONLY_WORDS)


def _is_opening(option):
    return option_mapping(option)[0] in OPENINGS


def item_assignments(shed):
    """Locatable assignments the Designer does not draw as a 3D opening."""
    return [
        assignment
        for assignment in shed.option_links.filter(option__is_locatable=True)
        .exclude(option__code__iexact="SOWB")
        .exclude(option__code__isnull=True, option__name__icontains="window box")
        .exclude(option__code="", option__name__icontains="window box")
        .select_related("option")
        .prefetch_related("floorplan_placements")
        .order_by("option__name", "pk")
        if not _is_opening(assignment.option)
    ]


def floorplan_items(shed):
    """Panel rows: one per occurrence of each item, with its saved position."""
    try:
        width, length = int(shed.width), int(shed.length)
    except (TypeError, ValueError):
        return []
    rows = []
    for assignment in item_assignments(shed):
        option = assignment.option
        placements = {
            p.placement_index: p for p in assignment.floorplan_placements.all()
        }
        for index in range(1, assignment.quantity + 1):
            saved = placements.get(index)
            rows.append(
                {
                    "assignment_id": assignment.pk,
                    "index": index,
                    "quantity": assignment.quantity,
                    "name": option.name,
                    "note": assignment.note,
                    "wall_only": _wall_only(option.name),
                    "width_ft": float(option.floorplan_width_ft or 3.0),
                    "placement": from_legacy(saved, width, length) if saved else None,
                    # A saved position the panel cannot show is kept unless the
                    # user changes this row.
                    "unreadable": bool(saved and not from_legacy(saved, width, length)),
                }
            )
    return rows


def _item_position(entry, width, length, wall_only):
    wall = entry.get("wall")
    if wall in (None, ""):
        return None
    lengths = designer_wall_lengths(width, length)
    if wall == "interior":
        if wall_only:
            raise ValueError("Doors and windows must be placed on a wall.")
        from_left, from_front = entry.get("from_left"), entry.get("from_front")
        for value, limit in ((from_left, length), (from_front, width)):
            if (
                not isinstance(value, (int, float))
                or isinstance(value, bool)
                or not math.isfinite(value)
                or not 0 <= value <= limit
            ):
                raise ValueError("Keep interior items inside the shed.")
        return {
            "wall": "interior",
            "pos_x": float(from_front),
            "pos_y": float(from_left),
        }
    if wall not in WALLS:
        raise ValueError("Choose a wall for each item.")
    along = entry.get("along")
    if (
        not isinstance(along, (int, float))
        or isinstance(along, bool)
        or not math.isfinite(along)
        or not 0 <= along <= lengths[wall]
    ):
        raise ValueError("Keep each item within the length of its wall.")
    return to_legacy(wall, along - lengths[wall] / 2, width, length)


def apply_floorplan_items(shed, entries, user):
    """Replace placements for the panel's items. Others are left alone.

    Rows that are not in ``entries`` keep their saved placement. An entry with
    no wall removes that occurrence's placement (a partial layout).
    """
    if entries is None:
        return
    if not isinstance(entries, list) or len(entries) > 500:
        raise ValueError("Review the floorplan items.")
    width, length = int(shed.width), int(shed.length)
    assignments = {a.pk: a for a in item_assignments(shed)}
    seen = set()
    changes = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("Review the floorplan items.")
        try:
            assignment_id, index = int(entry["assignment_id"]), int(entry["index"])
        except (KeyError, TypeError, ValueError):
            raise ValueError("Review the floorplan items.")
        assignment = assignments.get(assignment_id)
        if assignment is None or not 1 <= index <= assignment.quantity:
            # The option was removed or its quantity reduced in this save.
            continue
        if (assignment_id, index) in seen:
            raise ValueError("Each item can be placed once.")
        seen.add((assignment_id, index))
        position = _item_position(
            entry, width, length, _wall_only(assignment.option.name)
        )
        changes.append((assignment, index, position))
    for assignment, index, position in changes:
        FloorplanPlacement.objects.filter(
            option_assignment=assignment, placement_index=index
        ).delete()
        if position:
            FloorplanPlacement.objects.create(
                shed=shed,
                option_assignment=assignment,
                placement_index=index,
                placed_by=user,
                **position,
            )
    # Drop placements beyond an assignment's quantity, as the legacy editor did.
    for assignment in assignments.values():
        FloorplanPlacement.objects.filter(
            option_assignment=assignment, placement_index__gt=assignment.quantity
        ).delete()


def sync_notifications(shed, user):
    """Same unplaced-item reminders the legacy editor kept up to date."""
    from .views import _sync_floorplan_notifications

    _sync_floorplan_notifications(shed, user)


def _option_key(option):
    key, _ = option_mapping(option)
    if key in OPENINGS:
        # Deluxe is a shed-wide trim choice; fiberglass variants are distinct.
        return key.removeprefix("ned.")
    if key in SETTINGS:
        return SETTINGS[key][1:]
    return None


def _key_label(key):
    if isinstance(key, tuple):
        return key[0] if key[1] is True else f"{key[0]} {key[1]}"
    return feature_label(key)


def _design_counts(config):
    """Designer-mapped option counts implied by a configuration."""
    counts = defaultdict(int)
    openings = []
    for wall in WALLS:
        for opening in config["walls"].get(wall) or []:
            openings.append((wall, opening))
    for item in config.get("unplaced") or []:
        if not isinstance(item, dict) or not isinstance(item.get("opening"), dict):
            raise ValueError("Review the unplaced features.")
        openings.append((None, item["opening"]))
    for _, opening in openings:
        if not isinstance(opening, dict):
            raise ValueError("Choose a recognized door or window.")
        key = opening_keys(opening, config.get("trimLevel", "signature"))[-1]
        counts[key] += 1
    for field, value, quantity in setting_selections(config, [o for _, o in openings]):
        counts[(field, value)] += quantity
    return counts, openings


def _layout_problem(shed, config):
    """Why this design is more than a layout change, or ''."""
    preview = shed_preview(shed)["configuration"]
    if (
        config.get("style") != STYLE_IDS.get(shed.style)
        or config.get("width") != preview["width"]
        or config.get("length") != preview["length"]
    ):
        return "its size or style"
    if config.get("trimLevel") not in (None, preview["trimLevel"]):
        return "its trim level"
    if preview.get("roof") and config.get("roof") not in (None, preview["roof"]):
        return "its roof"
    colors = config.get("colors") or {}
    mapped = preview.get("colors") or {}
    for part, value in mapped.items():
        if not value or part not in colors:
            continue
        current = colors[part]
        if part == "door" and current == "match":
            if value in {mapped.get("siding"), mapped.get("trim")}:
                continue
        if value.endswith(":custom") and crosscut_color(config, part) == "custom":
            continue
        if current != value:
            return "its colors"
    return ""


def _option_problem(shed, design):
    current = defaultdict(int)
    for assignment in shed.option_links.select_related("option"):
        key = _option_key(assignment.option)
        if key is not None:
            current[key] += assignment.quantity
    keys = {k for k, n in design.items() if n} | {k for k, n in current.items() if n}
    trim_included = window_trim_included(
        STYLE_IDS.get(shed.style), "newengland" if shed.NED else "signature"
    )

    def differs(key):
        before, after = current.get(key, 0), design.get(key, 0)
        if isinstance(key, tuple):
            field, _ = key
            # Only some styles sell window trim as an option. Older sheds may
            # still list it where it is included.
            if field == "windowTrim" and trim_included:
                return False
            # Legacy sheds can have a roof material with no roof option; the
            # roof itself is checked separately by _layout_problem.
            if field == "roof" and not before:
                return False
            # These settings do not expose quantity in the Designer. Preserve
            # the historical quantity rather than repricing a layout-only save.
            if field not in {"shutters", "windowTrim"} and not field.startswith(
                "garageDoor."
            ):
                return bool(before) != bool(after)
        return before != after

    changed = sorted(_key_label(k) for k in keys if differs(k))
    return ", ".join(changed)


def _opening_positions(shed, openings):
    """Match each opening to an assignment occurrence and its new position."""
    width, length = int(shed.width), int(shed.length)
    slots = defaultdict(list)  # type -> [(assignment, index)]
    for assignment in shed.option_links.select_related("option").order_by("pk"):
        if _is_opening(assignment.option):
            kind = _option_key(assignment.option)
            for index in range(1, assignment.quantity + 1):
                slots[kind].append((assignment, index))
    result = {}
    pending = []
    for wall, opening in openings:
        position = to_legacy(wall, opening.get("x"), width, length) if wall else None
        kind = opening_keys(opening, "signature")[-1]
        wanted = (opening.get("assignment_id"), opening.get("index"))
        match = next(
            (
                slot
                for slot in slots[kind]
                if (slot[0].pk, slot[1]) == wanted and slot not in result
            ),
            None,
        )
        if match:
            result[match] = position
        else:
            pending.append((kind, position))
    for kind, position in pending:
        slot = next(s for s in slots[kind] if s not in result)
        result[slot] = position
    return result


def _error(message, status, **extra):
    return JsonResponse({"error": message, **extra}, status=status)


@login_required
@require_POST
def designer_layout(request, shed_id):
    """Save positions only, for a shed past To Order (Ordered, Inventory, Sold)."""
    from .designer_create import _validate_config
    from .designer_update import (
        SOURCE_MAX_AGE,
        SOURCE_SALT,
        UPDATABLE_STAGES,
        can_access_store,
        source_stamp,
    )

    try:
        if len(request.body) > 256 * 1024:
            raise ValueError("The configuration is too large.")
        payload = json.loads(request.body)
        token = payload["source_token"]
        config = payload["configuration"]
        items = payload.get("floorplan_items")
        if not isinstance(token, str):
            raise ValueError("Reopen this shed from CrossCut to save its layout.")
    except (ValueError, TypeError, KeyError) as exc:
        return _error(str(exc) or "Review the design configuration.", 422)

    try:
        source = signing.loads(token, salt=SOURCE_SALT, max_age=SOURCE_MAX_AGE)
    except signing.SignatureExpired:
        return _error(
            "This Designer tab is too old to save the layout. Reload the shed.",
            409,
            stale=True,
        )
    except signing.BadSignature:
        return _error("Reopen this shed from CrossCut to save its layout.", 403)
    if source.get("shed") != shed_id or source.get("user") != request.user.pk:
        return _error("Reopen this shed from CrossCut to save its layout.", 403)

    try:
        with transaction.atomic():
            shed = get_object_or_404(Shed.objects.select_for_update(), pk=shed_id)
            if not can_access_store(request.user, shed):
                return _error("You need access to this shed's store.", 403)
            if shed.status in UPDATABLE_STAGES:
                return _error("Use Update shed to save this design.", 409)
            if source.get("stamp") != source_stamp(shed):
                return _error(
                    "Someone changed this shed after you opened it. Reload it before saving the layout.",
                    409,
                    stale=True,
                )
            _validate_config(config)
            if not isinstance(config.get("walls"), dict):
                raise ValueError("Review the walls in this design.")
            status = shed.get_status_display()
            problem = _layout_problem(shed, config)
            if problem:
                return _error(
                    f"This shed is {status}, so only positions can be saved. "
                    f"Undo the change to {problem}, or save the design as a copy.",
                    422,
                )
            design, openings = _design_counts(config)
            changed = _option_problem(shed, design)
            if changed:
                return _error(
                    f"This shed is {status}, so only positions can be saved. "
                    f"The design changes these options: {changed}. "
                    "Undo those changes, or save the design as a copy.",
                    422,
                )
            for (assignment, index), position in _opening_positions(
                shed, openings
            ).items():
                FloorplanPlacement.objects.filter(
                    option_assignment=assignment, placement_index=index
                ).delete()
                if position:
                    FloorplanPlacement.objects.create(
                        shed=shed,
                        option_assignment=assignment,
                        placement_index=index,
                        placed_by=request.user,
                        **position,
                    )
            apply_floorplan_items(shed, items, request.user)
            saved = DesignerCreation.objects.filter(shed=shed).first()
            if saved:
                configuration = dict(saved.configuration)
                configuration["walls"] = config["walls"]
                configuration["tightFitWalls"] = config.get("tightFitWalls", [])
                saved.configuration = configuration
                saved.inventory_signature = inventory_signature(
                    shed, shed_preview(shed)
                )
                saved.save(update_fields=["configuration", "inventory_signature"])
            elif config.get("tightFitWalls"):
                # Legacy inventory sheds have no working copy yet. Retain the
                # explicit review flag so reopening cannot lose its meaning.
                DesignerCreation.objects.create(
                    user=request.user,
                    request_id=uuid4(),
                    digest=hashlib.sha256(
                        json.dumps(config, sort_keys=True).encode()
                    ).hexdigest(),
                    configuration=config,
                    inventory_signature=inventory_signature(shed, shed_preview(shed)),
                    shed=shed,
                )
            sync_notifications(shed, request.user)
            stamp = source_stamp(shed)
    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        IndexError,
        OverflowError,
        RecursionError,
        StopIteration,
    ) as exc:
        return _error(str(exc) or "Review the layout.", 422)

    return JsonResponse(
        {
            "shed_id": shed.pk,
            "source_token": signing.dumps(
                {"shed": shed.pk, "user": request.user.pk, "stamp": stamp},
                salt=SOURCE_SALT,
            ),
            "floorplan_items": floorplan_items(shed),
            "message": "Layout saved.",
        }
    )


def can_open_in_designer(shed):
    try:
        config = shed_preview(shed)["configuration"]
    except (TypeError, ValueError, OverflowError):
        return False
    return bool(config["style"]) and (
        0 < config["width"] <= 100 and 0 < config["length"] <= 100
    )


@login_required
def floorplan_route(request, shed_id):
    """Old Floorplan Editor bookmarks open the shed in the Designer."""
    from .views import floorplan_editor

    if getattr(settings, "FLOORPLAN_LEGACY_EDITOR", False):
        return floorplan_editor(request, shed_id)
    shed = get_object_or_404(Shed, pk=shed_id)
    if not can_open_in_designer(shed):
        messages.info(
            request,
            "This shed can't open in 3D yet, so its floorplan opened in the legacy editor. "
            "Review its style and size to use the Designer.",
        )
        return floorplan_editor(request, shed_id)
    return redirect(reverse("designer_open", args=[shed.pk]))

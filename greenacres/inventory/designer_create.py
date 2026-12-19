"""Create inventory records from a Designer working copy."""

import hashlib
import json
import math
import re
from collections import defaultdict
from uuid import UUID

from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.urls import reverse
from django.views.decorators.http import require_POST
from stores.helpers import get_default_store, get_user_stores

from .designer_import import (
    STYLE_IDS,
    inventory_signature,
    shed_preview,
)
from .designer_option_mapping import SETTINGS, OptionCatalog, opening_keys
from .forms import ShedForm, ShedOptionFormSet
from .models import DesignerCreation, FloorplanPlacement, Shed, ShedOption


def store_choices(user):
    stores = list(get_user_stores(user)) if user.is_authenticated else []
    preferred = get_default_store(user) if stores else None
    selected = (
        preferred if preferred in stores else stores[0] if len(stores) == 1 else None
    )
    return stores, selected


def _validate_config(config):
    # Only the notes field is free text. Other strings are Designer catalog IDs.
    # Keep imported source metadata and arbitrary nested objects out of a saved design.
    if not isinstance(config, dict) or "sourceImport" in config:
        raise ValueError("Choose an editable Designer configuration.")
    if not isinstance(config.get("notes", ""), str):
        raise ValueError("Enter plain text in design notes.")

    def check(value, depth=0):
        if depth > 6:
            raise ValueError("Invalid configuration structure.")
        if isinstance(value, dict):
            for key, item in value.items():
                if key in {"constructor", "prototype", "__proto__"} or not re.fullmatch(
                    r"[A-Za-z][A-Za-z0-9_]*", key
                ):
                    raise ValueError("Invalid configuration field.")
                check(item, depth + 1)
        elif isinstance(value, list):
            for item in value:
                check(item, depth + 1)
        elif isinstance(value, str) and not re.fullmatch(
            r"[A-Za-z0-9:#_. -]{0,100}", value
        ):
            raise ValueError("Review the Designer option identifiers.")

    check({key: value for key, value in config.items() if key != "notes"})
    for field in ("width", "length"):
        if type(config.get(field)) is not int or not 0 < config[field] <= 100:
            raise ValueError(f"Choose a valid {field}.")
    for field in ("porch", "buildOnSite", "shutters"):
        if field in config and type(config[field]) is not bool:
            raise ValueError(f"Review {field}.")
    if not isinstance(config.get("interior", []), list) or not isinstance(
        config.get("vents", {}), dict
    ):
        raise ValueError("Review interior and vent options.")


def _position(wall, offset, width, length):
    if not isinstance(offset, (float, int)) or not math.isfinite(offset):
        raise ValueError("Choose a finite opening position.")
    side, x, y = {
        "front": ("left", 0, length / 2 - offset),
        "back": ("right", width, length / 2 + offset),
        "left": ("front", width / 2 + offset, 0),
        "right": ("back", width / 2 - offset, length),
    }[wall]
    if not 0 <= x <= width or not 0 <= y <= length:
        raise ValueError("Place every opening within its wall.")
    return dict(wall=side, pos_x=x, pos_y=y)


def _mapped_rows(config):
    catalog = OptionCatalog(ShedOption.objects.all().order_by("pk"))
    rows = defaultdict(list)
    errors = []

    def add(*keys, position=None):
        try:
            option = catalog.resolve(*keys)
        except ValueError as exc:
            errors.append(str(exc))
        else:
            rows[option.pk].append(position)

    walls = config["walls"]
    if set(walls) != {"front", "back", "left", "right"} or config.get("unplaced"):
        raise ValueError("Place each opening on a wall before creating the shed.")
    garage_count = 0
    for wall, openings in walls.items():
        if not isinstance(openings, list) or len(openings) > 100:
            raise ValueError("Review the number of openings on each wall.")
        for opening in openings:
            keys = opening_keys(opening, config.get("trimLevel", "signature"))
            for flag in ("shutters", "windowTrim"):
                if flag in opening and type(opening[flag]) is not bool:
                    raise ValueError("Review each window's shutters and trim.")
            add(
                *keys,
                position=_position(
                    wall, opening["x"], config["width"], config["length"]
                ),
            )
            if opening["type"].startswith("win"):
                if opening.get("shutters"):
                    add("shutters")
                if opening.get("windowTrim"):
                    if config.get("trimLevel") == "newengland":
                        add("ned_window_trim", "window_trim")
                    else:
                        add("window_trim")
            if opening["type"] == "garage":
                garage_count += 1

    def add_setting(field, value, *, count=1):
        candidates = [
            key
            for key, (_, target, option_value) in SETTINGS.items()
            if target == field and option_value == value
        ]
        if field == "siding" and value == "lap":
            candidates = [
                (
                    "siding_lap"
                    if config.get("sidingMaterial") == "vinyl"
                    else "siding_lp_lap"
                )
            ]
        elif field == "roof" and value == "metal":
            candidates = [
                "metal_roof_barn" if "barn" in config["style"] else "metal_roof_other"
            ]
        if not candidates:
            errors.append(f"Inventory cannot map {field}: {value}.")
        else:
            for _ in range(count):
                add(*candidates)

    if garage_count:
        garage = config.get("garageDoor", {})
        if not isinstance(garage, dict):
            raise ValueError("Review garage door options.")
        for field, default in (
            ("style", "standard"),
            ("panel", "sp"),
            ("windows", "none"),
            ("color", "white"),
        ):
            value = garage.get(field, default)
            # Standard garage doors do not have Homestead window inserts.
            if field == "windows" and garage.get("style", "standard") == "standard":
                continue
            if value != default:
                add_setting(f"garageDoor.{field}", value, count=garage_count)

    # Each selected non-opening setting must map to an actual ShedOption.
    # Check values explicitly so unexpected configuration IDs cannot be dropped.
    for field, default in (
        ("wallRaise", 0),
        ("siding", "panel"),
        ("roof", "shingles"),
        ("vents.gable", "none"),
        ("vents.cupola", "none"),
        ("vents.copper", False),
        ("vents.ridge", False),
        ("flooring", "standard"),
        ("porch", False),
        ("buildOnSite", False),
    ):
        if field.startswith("vents."):
            value = config.get("vents", {}).get(field.split(".")[1], default)
        else:
            value = config.get(field, default)
        if type(value) is not type(default):
            raise ValueError(f"Review {field}.")
        if value == default:
            continue
        add_setting(field, value)
    interior = config.get("interior", [])
    lofts = [
        value
        for value in interior
        if isinstance(value, str) and value.startswith("loft")
    ]
    if "loft" in lofts or len(set(lofts)) > 1:
        errors.append("Choose exactly one of the four storage loft variants.")
    for value in dict.fromkeys(interior):
        if value != "loft":
            add_setting("interior", value)
    if errors:
        raise ValueError(" ".join(dict.fromkeys(errors)))
    return rows


def _forms(config, stage, store):
    colors = config["colors"]

    def color(key):
        val = colors.get(key) or ""
        if val == "match":
            val = colors.get(
                "trim" if config.get("trimLevel") == "newengland" else "siding", ""
            )
        return val.partition(":")[2]

    windows = [
        opening
        for wall in config["walls"].values()
        for opening in wall
        if opening["type"].startswith("win")
    ]
    door_walls = {
        wall
        for wall, openings in config["walls"].items()
        if any(
            o["type"] in {"single", "double5", "double6", "garage"} for o in openings
        )
    }
    side = bool(door_walls & {"front", "back"})
    gable = bool(door_walls & {"left", "right"})
    door_location = (
        Shed.DoorLocation.BOTH
        if side and gable
        else (
            Shed.DoorLocation.SIDE if side else Shed.DoorLocation.GABLE if gable else ""
        )
    )
    data = dict(
        door_location=door_location,
        width=config["width"],
        length=config["length"],
        style=next(
            (key for key, value in STYLE_IDS.items() if value == config["style"]), ""
        ),
        siding_painted=config.get("sidingMaterial", "paint") != "vinyl",
        lp_smart_siding=config.get("sidingMaterial", "paint") != "vinyl",
        NED=config.get("trimLevel") == "newengland",
        siding_color=color("siding"),
        trim_color=color("trim"),
        window_trim_color=(
            color("trim") if any(o.get("windowTrim") for o in windows) else ""
        ),
        shutter_color=(
            color("shutter") if any(o.get("shutters") for o in windows) else ""
        ),
        door_color=color("door"),
        roofing_color=color("roof"),
        notes=config.get("notes", ""),
        status=stage,
        store=store.pk,
        planner_assigned_deck="lower",
    )
    form = ShedForm(data)
    if not form.is_valid():
        raise ValueError(form.errors.as_text())
    rows = _mapped_rows(config)
    prefix = ShedOptionFormSet.get_default_prefix()
    fields = {f"{prefix}-TOTAL_FORMS": len(rows), f"{prefix}-INITIAL_FORMS": 0}
    for i, (pk, occurrences) in enumerate(rows.items()):
        fields[f"{prefix}-{i}-option"] = pk
        fields[f"{prefix}-{i}-quantity"] = len(occurrences)
    formset = ShedOptionFormSet(fields, instance=form.instance, parent_form=form)
    if not formset.is_valid():
        raise ValueError(str(formset.non_form_errors().as_text() or formset.errors))
    return form, formset, rows


@login_required
@require_POST
def designer_create(request):
    stores, selected = store_choices(request.user)
    if not stores:
        return JsonResponse(
            {"error": "You need access to an active store."}, status=403
        )
    try:
        if len(request.body) > 256 * 1024:
            raise ValueError("The configuration is too large.")
        payload = json.loads(request.body)
        key = UUID(payload["request_id"])
        config, stage = payload["configuration"], payload["stage"]
        if stage not in (Shed.Status.WISH_LIST, Shed.Status.TO_ORDER):
            raise ValueError("Choose Wishlist or To Order.")
        if payload.get("store_id") is not None:
            selected = next(
                (s for s in stores if str(s.pk) == str(payload["store_id"])), None
            )
            if not selected:
                return JsonResponse(
                    {"error": "Choose an authorized active store."}, status=403
                )
        if not selected:
            raise ValueError("Select the store for this shed.")
        _validate_config(config)
        digest = hashlib.sha256(
            json.dumps(
                [config, stage, selected.pk], sort_keys=True, allow_nan=False
            ).encode()
        ).hexdigest()
        with transaction.atomic():
            # Write first, so simultaneous SQLite requests need not upgrade
            # a shared read lock. The unique constraint serializes replays.
            try:
                with transaction.atomic():
                    record = DesignerCreation.objects.create(
                        user=request.user,
                        request_id=key,
                        digest=digest,
                        configuration=config,
                    )
                created = True
            except IntegrityError:
                record = DesignerCreation.objects.filter(
                    user=request.user, request_id=key
                ).first()
                if record is None:
                    raise
                created = False
            if record.digest != digest:
                return JsonResponse(
                    {
                        "error": "This request was already used for a different configuration."
                    },
                    status=409,
                )
            if created:
                form, formset, rows = _forms(config, stage, selected)
                record.shed = form.save()
                formset.instance = record.shed
                for assignment in formset.save():
                    for index, position in enumerate(rows[assignment.option_id], 1):
                        if position:
                            FloorplanPlacement.objects.create(
                                shed=record.shed,
                                option_assignment=assignment,
                                placement_index=index,
                                placed_by=request.user,
                                **position,
                            )
                record.inventory_signature = inventory_signature(
                    record.shed, shed_preview(record.shed)
                )
                record.save(update_fields=["shed", "inventory_signature"])
        return JsonResponse(
            {
                "shed_id": record.shed_id,
                "url": f"{reverse('wishlist')}#designer-shed-{record.shed_id}",
            },
            status=201 if created else 200,
        )
    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        OverflowError,
        RecursionError,
    ) as exc:
        return JsonResponse(
            {"error": str(exc) or "Review the design configuration."}, status=422
        )

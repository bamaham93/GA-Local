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
    OPENING_ALIASES,
    SETTING_ALIASES,
    STYLE_IDS,
    _normalized_name,
    inventory_signature,
    shed_preview,
)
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
    catalog = defaultdict(list)
    for option in ShedOption.objects.all().order_by("pk"):
        name = _normalized_name(option.name)
        if name in OPENING_ALIASES:
            catalog[OPENING_ALIASES[name]].append(option)
        elif name in SETTING_ALIASES:
            catalog[SETTING_ALIASES[name]].append(option)
    rows = defaultdict(list)

    def add(key, position=None):
        matches = catalog[key]
        if len(matches) > 1:
            raise ValueError(
                f"Multiple inventory options match {key}. Review the catalog."
            )
        if not matches:
            raise ValueError(
                f"No inventory option matches {key}. Review the option catalog."
            )
        rows[matches[0].pk].append(position)

    walls = config["walls"]
    if set(walls) != {"front", "back", "left", "right"} or config.get("unplaced"):
        raise ValueError("Place each opening on a wall before creating the shed.")
    for wall, openings in walls.items():
        if not isinstance(openings, list) or len(openings) > 100:
            raise ValueError("Review the number of openings on each wall.")
        for opening in openings:
            kind = opening["type"]
            if kind not in OPENING_ALIASES.values():
                raise ValueError("Choose a recognized door or window.")
            for flag in ("shutters", "windowTrim"):
                if flag in opening and type(opening[flag]) is not bool:
                    raise ValueError("Review each window’s shutters and trim.")
            add(kind, _position(wall, opening["x"], config["width"], config["length"]))
            if kind.startswith("win"):
                for field in ("shutters", "windowTrim"):
                    if opening.get(field):
                        add((field, True))
    # CrossCut has no verified catalog mapping for these Designer specifications.
    # Keep the working copy editable and identify the choices that need correction.
    vents = config.get("vents", {})
    unsupported = []
    for key, default, label in [
        ("wallRaise", 0, "raised walls"),
        ("siding", "panel", "siding profile"),
    ]:
        if config.get(key, default) != default:
            unsupported.append(label)
    if vents.get("gable", "none") != "none":
        unsupported.append("gable vents")
    if vents.get("cupola", "none") != "none" or vents.get("copper"):
        unsupported.append("cupola")
    for opening in (o for wall in walls.values() for o in wall):
        if any(
            opening.get(key, value) != value
            for key, value in (
                ("finish", "wood"),
                ("lite", "standard"),
                ("hung", "slab"),
            )
        ):
            unsupported.append("door finish, glazing or hanging")
        if opening["type"] == "garage" and any(
            config.get("garageDoor", {}).get(key, value) != value
            for key, value in (
                ("style", "standard"),
                ("panel", "sp"),
                ("windows", "none"),
                ("color", "white"),
            )
        ):
            unsupported.append("garage door details")
    if unsupported:
        raise ValueError(
            "Inventory cannot map these choices yet: "
            + ", ".join(dict.fromkeys(unsupported))
            + ". Revise the design before creating the shed."
        )
    for field, value in set(SETTING_ALIASES.values()):
        if field in {"shutters", "windowTrim"}:
            continue
        if field == "interior":
            selected = value in config.get("interior", [])
        elif field == "vents.ridge":
            selected = config.get("vents", {}).get("ridge") is True
        else:
            selected = config.get(field) == value
        if selected:
            add((field, value))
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
    data = dict(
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

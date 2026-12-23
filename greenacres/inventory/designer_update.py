"""Update the source shed of a Designer launch, or reopen its saved design.

A launch from CrossCut carries a signed source token. It names the shed, the
user who opened it and a fingerprint of the shed as it was then. The token is
rendered into the page and kept in the tab's sessionStorage; it is never part
of a shareable URL, so a shared link alone cannot update the record.

Copies reuse the Designer create flow (``designer_create``), which builds a new
record from the design alone and so never carries a source customer or load.
"""

import hashlib
import json
from uuid import uuid4

from django.contrib.auth.decorators import login_required
from django.core import signing
from django.db import transaction
from django.forms.models import model_to_dict
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.views.decorators.http import require_POST
from stores.helpers import get_user_stores

from .designer_create import _forms, _validate_config
from .designer_import import (
    inventory_signature,
    shed_preview,
)
from .designer_layout import apply_floorplan_items, floorplan_items, sync_notifications
from .designer_option_mapping import OPENINGS, option_mapping
from .forms import ShedForm, ShedOptionFormSet
from .models import (
    DesignerCreation,
    FloorplanPlacement,
    Shed,
    ShedOption,
    ShedOptionAssignment,
)

SOURCE_SALT = "inventory.designer-source"
SOURCE_MAX_AGE = 24 * 60 * 60
UPDATABLE_STAGES = (Shed.Status.WISH_LIST, Shed.Status.TO_ORDER)

# Shed fields the Designer owns. Everything else on the record (identity,
# status, store, customer, serial, load, dates, notes) is left untouched.
DESIGN_FIELDS = (
    "width",
    "length",
    "style",
    "siding_painted",
    "lp_smart_siding",
    "NED",
    "siding_color",
    "trim_color",
    "shutter_color",
    "window_trim_color",
    "door_color",
    "roofing_color",
    "door_location",
)

# Fields shared by CrossCut and the Designer. When reopening a saved design,
# the current CrossCut value wins for these; per-feature settings (opening
# positions, per-window trim/shutters, vents, door finishes) come from the
# saved configuration.
SHARED_COLOR_PARTS = ("siding", "trim", "roof", "door", "shutter")


def can_access_store(user, shed):
    stores = get_user_stores(user)
    if shed.store_id is None:
        return stores.exists()
    return stores.filter(pk=shed.store_id).exists()


def source_stamp(shed):
    """Fingerprint of the shed record, its options, placements and saved design."""
    # Shed has no modified timestamp, so fingerprint every stored field. Any
    # colleague's save that changes the record changes the stamp.
    record = Shed.objects.filter(pk=shed.pk).values().get()
    assignments = list(
        ShedOptionAssignment.objects.filter(shed=shed)
        .order_by("pk")
        .values_list(
            "pk", "option_id", "quantity", "color", "window_grid_color", "note"
        )
    )
    placements = list(
        FloorplanPlacement.objects.filter(shed=shed)
        .order_by("pk")
        .values_list("pk", "option_assignment_id", "placement_index", "wall")
    )
    positions = list(
        FloorplanPlacement.objects.filter(shed=shed)
        .order_by("pk")
        .values_list("pos_x", "pos_y")
    )
    saved = (
        DesignerCreation.objects.filter(shed=shed)
        .values_list("configuration", flat=True)
        .first()
    )
    raw = json.dumps(
        [
            record,
            assignments,
            placements,
            [[float(x), float(y)] for x, y in positions],
            saved,
        ],
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(raw.encode()).hexdigest()


def source_binding(request, shed):
    """Context for a launch from CrossCut, or None if this user cannot save."""
    if not request.user.is_authenticated or not can_access_store(request.user, shed):
        return None
    token = signing.dumps(
        {"shed": shed.pk, "user": request.user.pk, "stamp": source_stamp(shed)},
        salt=SOURCE_SALT,
    )
    return {
        "shed_id": shed.pk,
        "serial": shed.serial,
        "status": shed.status,
        "status_label": shed.get_status_display(),
        "can_update": shed.status in UPDATABLE_STAGES,
        "token": token,
        "update_url": reverse("designer_update", args=[shed.pk]),
        # Issue #616: later-stage sheds can still correct their layout.
        "can_layout": shed.status not in UPDATABLE_STAGES,
        "layout_url": reverse("designer_layout", args=[shed.pk]),
        "floorplan_items": floorplan_items(shed),
    }


def reopen_configuration(shed, saved):
    """Saved per-feature design with later CrossCut edits to shared fields.

    Each shared field is applied explicitly and only when CrossCut maps it to
    a Designer value; nothing else is reset to Designer defaults.
    """
    config = json.loads(json.dumps(saved))
    try:
        current = shed_preview(shed)["configuration"]
    except (TypeError, ValueError, OverflowError):
        return config
    if current.get("style"):
        config["style"] = current["style"]
    for field in ("width", "length"):
        if 0 < current[field] <= 100:
            config[field] = current[field]
    config["trimLevel"] = current["trimLevel"]
    if "sidingMaterial" in config:
        config["sidingMaterial"] = current["siding_material"]
    if current.get("roof"):
        config["roof"] = current["roof"]
    colors = dict(config.get("colors") or {})
    mapped = current.get("colors") or {}
    for part in SHARED_COLOR_PARTS:
        value = mapped.get(part)
        if not value:
            continue
        # "match" (Standard) is stored in CrossCut as a concrete color. Keep it
        # while CrossCut still holds a color that the standard door uses.
        if (
            part == "door"
            and colors.get("door") == "match"
            and value in {mapped.get("siding"), mapped.get("trim")}
        ):
            continue
        colors[part] = value
    config["colors"] = colors
    return config


def _design_option_ids():
    return {
        option.pk
        for option in ShedOption.objects.all()
        if option_mapping(option)[0] is not None
    }


def _ned_trim_windows(shed):
    """Windows of a Signature shed ordered with New England trim.

    The Designer has one trim choice, so keep that product on an update. A
    Deluxe shed includes the trim, so any row it has is not carried over.
    """
    if shed.NED:
        return 0
    return sum(
        assignment.quantity
        for assignment in shed.option_links.select_related("option")
        if option_mapping(assignment.option)[0] == "ned_window_trim"
    )


def _update_forms(shed, design, rows):
    """Bind CrossCut's own shed and option forms, as the edit page does.

    Design fields come from the Designer; all other fields keep their saved
    values. Options without a Designer mapping are kept as they are.
    """
    form_fields = ShedForm(instance=shed).fields
    data = model_to_dict(shed, fields=list(form_fields))
    data = {key: ("" if value is None else value) for key, value in data.items()}
    for key in ("siding_painted", "lp_smart_siding", "NED"):
        data[key] = "on" if design[key] else ""
    for key in DESIGN_FIELDS:
        if key not in ("siding_painted", "lp_smart_siding", "NED"):
            data[key] = design[key]
    form = ShedForm(data, instance=shed)

    design_options = _design_option_ids()
    prefix = ShedOptionFormSet.get_default_prefix()
    existing = list(
        ShedOptionAssignment.objects.filter(shed=shed)
        .select_related("option")
        .order_by("pk")
    )
    # The single-choice control must never silently collapse multi-dormer orders.
    if (
        sum(
            assignment.quantity
            for assignment in existing
            if (option_mapping(assignment.option)[0] or "").startswith("dormer_")
        )
        > 1
    ):
        raise ValueError(
            "This shed has multiple dormers. Review them in CrossCut before updating."
        )
    fields = {}
    remaining = dict(rows)
    for i, assignment in enumerate(existing):
        fields.update(
            {
                f"{prefix}-{i}-id": assignment.pk,
                f"{prefix}-{i}-shed": shed.pk,
                f"{prefix}-{i}-option": assignment.option_id,
                f"{prefix}-{i}-quantity": assignment.quantity,
                f"{prefix}-{i}-color": assignment.color,
                f"{prefix}-{i}-window_grid_color": assignment.window_grid_color,
                f"{prefix}-{i}-note": assignment.note,
            }
        )
        if assignment.option_id in remaining:
            fields[f"{prefix}-{i}-quantity"] = len(remaining.pop(assignment.option_id))
        elif assignment.option_id in design_options:
            fields[f"{prefix}-{i}-DELETE"] = "on"
    for j, (pk, occurrences) in enumerate(remaining.items(), len(existing)):
        fields[f"{prefix}-{j}-option"] = pk
        fields[f"{prefix}-{j}-quantity"] = len(occurrences)
    fields[f"{prefix}-TOTAL_FORMS"] = len(existing) + len(remaining)
    fields[f"{prefix}-INITIAL_FORMS"] = len(existing)
    formset = ShedOptionFormSet(fields, instance=shed, parent_form=form)
    form_valid = form.is_valid()
    if not (formset.is_valid() and form_valid):
        errors = form.non_field_errors().as_text() or form.errors.as_text()
        raise ValueError(
            errors
            or formset.non_form_errors().as_text()
            or "Review this shed's options in CrossCut."
        )
    return form, formset


def _error(message, status, **extra):
    return JsonResponse({"error": message, **extra}, status=status)


@login_required
@require_POST
def designer_update(request, shed_id):
    try:
        if len(request.body) > 256 * 1024:
            raise ValueError("The configuration is too large.")
        payload = json.loads(request.body)
        token = payload["source_token"]
        config = payload["configuration"]
        items = payload.get("floorplan_items")
        if not isinstance(token, str):
            raise ValueError("Reopen this shed from CrossCut to update it.")
    except (ValueError, TypeError, KeyError) as exc:
        return _error(str(exc) or "Review the design configuration.", 422)

    try:
        source = signing.loads(token, salt=SOURCE_SALT, max_age=SOURCE_MAX_AGE)
    except signing.SignatureExpired:
        return _error(
            "This Designer tab is too old to update the shed. Reload it, or save a copy.",
            409,
            stale=True,
        )
    except signing.BadSignature:
        return _error("Reopen this shed from CrossCut to update it.", 403)
    if source.get("shed") != shed_id or source.get("user") != request.user.pk:
        return _error("Reopen this shed from CrossCut to update it.", 403)

    try:
        with transaction.atomic():
            shed = get_object_or_404(Shed.objects.select_for_update(), pk=shed_id)
            if not can_access_store(request.user, shed):
                return _error("You need access to this shed's store.", 403)
            if shed.status not in UPDATABLE_STAGES:
                return _error(
                    f"This shed is {shed.get_status_display()}. Save the design as a copy instead.",
                    409,
                )
            if source.get("stamp") != source_stamp(shed):
                return _error(
                    "Someone changed this shed after you opened it. Reload it, or save your design as a copy.",
                    409,
                    stale=True,
                )
            _validate_config(config)
            stores = list(get_user_stores(request.user))
            design_form, _, rows = _forms(
                config,
                shed.status,
                shed.store or stores[0],
                ned_trim_windows=_ned_trim_windows(shed),
            )
            design = {key: design_form.cleaned_data[key] for key in DESIGN_FIELDS}
            form, formset = _update_forms(shed, design, rows)

            for key in DESIGN_FIELDS:
                setattr(shed, key, form.cleaned_data[key])
            shed.save(update_fields=list(DESIGN_FIELDS))
            formset.save()
            design_options = _design_option_ids()
            for assignment in ShedOptionAssignment.objects.filter(
                shed=shed, option_id__in=design_options
            ).select_related("option"):
                if option_mapping(assignment.option)[0] not in OPENINGS:
                    # Settings such as a workbench have no 3D position; the
                    # floorplan items list places them (#616).
                    continue
                FloorplanPlacement.objects.filter(option_assignment=assignment).delete()
                positions = rows.get(assignment.option_id, [])
                for index, position in enumerate(positions, 1):
                    if position:
                        FloorplanPlacement.objects.create(
                            shed=shed,
                            option_assignment=assignment,
                            placement_index=index,
                            placed_by=request.user,
                            **position,
                        )
            apply_floorplan_items(shed, items, request.user)
            sync_notifications(shed, request.user)
            saved = DesignerCreation.objects.filter(shed=shed).first()
            # Form validation mutates unsaved fields (for example nullable notes).
            # Fingerprint the record actually persisted, not the form instance.
            shed.refresh_from_db()
            signature = inventory_signature(shed, shed_preview(shed))
            if saved:
                saved.configuration = config
                saved.inventory_signature = signature
                saved.save(update_fields=["configuration", "inventory_signature"])
            else:
                DesignerCreation.objects.create(
                    user=request.user,
                    request_id=uuid4(),
                    digest=hashlib.sha256(
                        json.dumps(config, sort_keys=True).encode()
                    ).hexdigest(),
                    configuration=config,
                    inventory_signature=signature,
                    shed=shed,
                )
            stamp = source_stamp(shed)
    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        IndexError,
        OverflowError,
        RecursionError,
    ) as exc:
        return _error(str(exc) or "Review the design configuration.", 422)

    return JsonResponse(
        {
            "shed_id": shed.pk,
            "source_token": signing.dumps(
                {"shed": shed.pk, "user": request.user.pk, "stamp": stamp},
                salt=SOURCE_SALT,
            ),
            "url": f"{reverse('wishlist')}#designer-shed-{shed.pk}",
        }
    )

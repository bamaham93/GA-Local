"""Read-only, schematic geometry for the load review visualization."""

from decimal import ROUND_CEILING, Decimal, InvalidOperation

from delivery.constraints import (
    CLAMP_LENGTH_INCHES,
    MARGIN_BETWEEN_SHEDS_INCHES,
    NED_EAVES_INCHES,
    SIGNATURE_EAVES_INCHES,
)
from delivery.services.shed_heights import (
    DEFAULT_HEIGHT_SETTINGS,
    get_height_alert,
    get_height_settings,
)
from inventory.models import ExtraLoadItem, ShadeStructure, Shed, ShedShipmentPart

DECK_LENGTHS = {"top": Decimal("10"), "lower": Decimal("43")}


def deck_lengths(item_configs):
    profile = (item_configs or {}).get("_trailer")
    if not profile:
        return DECK_LENGTHS.copy()
    return {deck: Decimal(profile[f"{deck}_length_ft"]) for deck in DECK_LENGTHS}


def _positive_dimension(value):
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return float(number) if number.is_finite() and number > 0 else None


def _dimensions(item):
    kit = bool(getattr(item, "is_kit", False) or getattr(item, "kit", False))
    length = getattr(item, "kit_length", None) if kit else None
    width = getattr(item, "kit_width", None) if kit else None
    return (
        _positive_dimension(length or getattr(item, "length", None)),
        _positive_dimension(width or getattr(item, "width", None)),
    )


def _kind(item):
    if isinstance(item, Shed):
        return "shed"
    if isinstance(item, ShadeStructure):
        return "shade structure"
    if isinstance(item, ShedShipmentPart):
        return "shed part"
    if isinstance(item, ExtraLoadItem):
        return "extra item"
    return "item"


def build_load_visualization(
    top_deck, lower_deck, undecided, item_configs=None, *, height_settings=None
):
    """Represent base and allowance-adjusted lengths; positions are illustrative."""
    config_was_provided = item_configs is not None
    item_configs = item_configs or {}
    defaults = item_configs.get("_defaults", {})
    default_margin = MARGIN_BETWEEN_SHEDS_INCHES if config_was_provided else 0
    default_eaves = NED_EAVES_INCHES if config_was_provided else 0
    default_clamps = CLAMP_LENGTH_INCHES if config_was_provided else 0
    margin_inches = _nonnegative_dimension(
        defaults.get("margin_between_sheds_inches", default_margin)
    )
    eaves_per_side_inches = _nonnegative_dimension(
        defaults.get("ned_eaves_per_side_inches", default_eaves)
    )
    signature_eaves = defaults.get(
        "signature_eaves_per_side_inches",
        SIGNATURE_EAVES_INCHES if config_was_provided else 0,
    )
    clamp_inches = _nonnegative_dimension(
        defaults.get("clamp_length_inches", default_clamps)
    )
    has_sheds = any(
        isinstance(item, Shed)
        for items in (top_deck, lower_deck, undecided)
        for item in items
    )
    lengths = deck_lengths(item_configs)
    height_settings = dict(
        height_settings
        or (get_height_settings() if has_sheds else DEFAULT_HEIGHT_SETTINGS)
    )
    if profile := item_configs.get("_trailer"):
        for deck in lengths:
            height_settings[f"{deck}_deck_height_inches"] = profile[
                f"{deck}_height_inches"
            ]
    from delivery.services.load_planner import _build_base_height_map

    base_heights = _build_base_height_map() if has_sheds else {}
    decks = []
    unplaced = []
    height_alerts = []
    overhang_alerts = []
    tallest_shed = None
    top_deck_overhang_inches = 0.0
    lower_front_clearance_inches = 0.0
    for deck_name, items in (("top", top_deck), ("lower", lower_deck)):
        leading_clearance_inches = (
            lower_front_clearance_inches if deck_name == "lower" else 0.0
        )
        position = leading_clearance_inches / 12
        raw_used = 0.0
        allowance_total_inches = leading_clearance_inches
        boxes = []
        measurable_items = [(item, *_dimensions(item)) for item in items]
        measurable_ids = {
            id(entry[0]) for entry in measurable_items if entry[1] is not None
        }
        for item_index, item in enumerate(items):
            length, width = _dimensions(item)
            label = str(
                getattr(item, "serial", None)
                or getattr(item, "name", None)
                or getattr(item, "part_name", None)
                or f"Item {item.pk}"
            )
            if length is None:
                unplaced.append(f"{label} (length unavailable)")
                continue
            item_key = f"shed_{getattr(item, 'pk', '')}"
            item_config = (
                item_configs.get(item_key, {}) if isinstance(item, Shed) else {}
            )
            built_shed = isinstance(item, Shed) and not item.is_kit
            signature = built_shed and not item.NED
            # A hip roof (Provincial) has eaves on all four sides at either trim level.
            if signature and item.style != Shed.Style.PROVINCIAL:
                front_eaves_inches = _nonnegative_dimension(signature_eaves)
            elif signature or (
                getattr(item, "NED", False) and not getattr(item, "is_kit", False)
            ):
                front_eaves_inches = eaves_per_side_inches
            else:
                front_eaves_inches = 0
            rear_eaves_inches = front_eaves_inches
            eaves_inches = front_eaves_inches + rear_eaves_inches
            item_clamp_inches = (
                clamp_inches if item_config.get("clamps_required") else 0
            )
            has_following_item = any(
                id(candidate) in measurable_ids for candidate in items[item_index + 1 :]
            )
            margin_after_inches = margin_inches if has_following_item else 0
            loaded_length = (
                length + (eaves_inches + item_clamp_inches + margin_after_inches) / 12
            )
            is_first_lower_item = deck_name == "lower" and not boxes
            top_overhang_before_inches = (
                top_deck_overhang_inches if is_first_lower_item else 0
            )
            clearance_before_inches = (
                max(margin_inches, MARGIN_BETWEEN_SHEDS_INCHES)
                if is_first_lower_item
                else 0
            )
            allocated_length = (
                loaded_length
                + (top_overhang_before_inches + clearance_before_inches) / 12
            )
            allowance_inches = eaves_inches + item_clamp_inches + margin_after_inches
            box_data = {
                "label": label,
                "kind": _kind(item),
                "id": getattr(item, "pk", None),
                "length": length,
                "eaves_inches": eaves_inches,
                "front_eaves_inches": front_eaves_inches,
                "rear_eaves_inches": rear_eaves_inches,
                "is_signature": signature,
                "top_deck_overhang_inches": top_overhang_before_inches,
                "front_clearance_inches": clearance_before_inches,
                "allocated_length": allocated_length,
                "clamp_inches": item_clamp_inches,
                "margin_inches": margin_after_inches,
                "allowance_inches": allowance_inches,
                "loaded_length": loaded_length,
                "width": width,
                # Clamps go on the leading eave, so their room is ahead of the shed.
                "x": position + (item_clamp_inches + front_eaves_inches) / 12,
                "beyond_deck": round(position + loaded_length, 8)
                > float(lengths[deck_name]),
                "clamps_required": bool(item_config.get("clamps_required")),
                "clamps_reviewed": "clamps_required" in item_config,
                "clamps_stale": False,  # set by add_clamp_state
            }
            # Where the rear eave ends. The gap behind it is not cargo.
            physical_end = position + length + (item_clamp_inches + eaves_inches) / 12
            trailer_end = (
                float(lengths["top"]) if deck_name == "lower" else 0
            ) + physical_end
            trailer_length = sum(float(value) for value in lengths.values())
            if round(trailer_end - trailer_length, 8) > 0:
                overhang_inches = int(
                    (
                        Decimal(str(round((trailer_end - trailer_length) * 12, 8)))
                    ).to_integral_value(rounding=ROUND_CEILING)
                )
                overhang_alerts.append(
                    {
                        "item_label": label,
                        "deck_label": (
                            "top deck" if deck_name == "top" else "lower deck"
                        ),
                        "overhang_inches": overhang_inches,
                        "overhang_feet": overhang_inches // 12,
                        "overhang_remainder_inches": overhang_inches % 12,
                    }
                )
            if isinstance(item, Shed):
                from delivery.validators import get_shed_ground_height

                # One authoritative ground coordinate; derive the box height from it
                # rather than independently rounding two separate calculations.
                ground_height_inches = int(
                    (
                        get_shed_ground_height(
                            item,
                            deck_name,
                            height_settings=height_settings,
                            base_heights=base_heights,
                        )
                        * Decimal(12)
                    ).quantize(Decimal("1"))
                )
                deck_height_inches = int(
                    height_settings[f"{deck_name}_deck_height_inches"]
                )
                shed_height_inches = ground_height_inches - deck_height_inches
                if (
                    tallest_shed is None
                    or ground_height_inches > tallest_shed["height_inches"]
                ):
                    tallest_shed = {
                        "item_label": label,
                        "height_inches": ground_height_inches,
                        "shed_height_inches": shed_height_inches,
                        "deck_height_inches": deck_height_inches,
                        "deck_name": deck_name,
                        "shed_id": item.pk,
                        "has_height_override": item.overall_height_override_inches
                        is not None,
                        "height_override_note": item.height_override_note,
                    }
                box_data.update(
                    {
                        "shed_id": item.pk,
                        "is_kit": item.is_kit,
                        "shed_style": item.get_style_display(),
                        "shed_trim_level": "Deluxe" if item.NED else "Signature",
                        "shed_door_location": item.door_location or "not specified",
                        "shed_size": (
                            f"{width:g} x {length:g} ft"
                            if width
                            else f"{length:g} ft long"
                        ),
                        "overall_height_inches": shed_height_inches,
                        "overall_height_feet": shed_height_inches // 12,
                        "overall_height_remainder_inches": shed_height_inches % 12,
                        "shed_height_inches": shed_height_inches,
                        "deck_height_inches": deck_height_inches,
                        "ground_height_inches": ground_height_inches,
                        "height_override_note": item.height_override_note,
                        "has_height_override": item.overall_height_override_inches
                        is not None,
                        "height_alert": get_height_alert(
                            ground_height_inches, height_settings
                        ),
                    }
                )

            boxes.append(box_data)
            raw_used += length
            allowance_total_inches += allowance_inches
            position += loaded_length
        remaining_inches = round((float(lengths[deck_name]) - position) * 12, 6)
        decks.append(
            {
                "name": deck_name,
                "height_inches": height_settings[f"{deck_name}_deck_height_inches"],
                "remaining_inches": remaining_inches,
                "difference_inches": abs(remaining_inches),
                "leading_clearance_inches": leading_clearance_inches,
                "top_deck_overhang_inches": (
                    top_deck_overhang_inches if deck_name == "lower" else 0
                ),
                "length": float(lengths[deck_name]),
                "used": position,
                "raw_used": raw_used,
                "allowance_inches": allowance_total_inches,
                "boxes": boxes,
            }
        )
        if deck_name == "top":
            top_deck_overhang_inches = max(0.0, -remaining_inches)
            has_lower_items = any(
                _dimensions(item)[0] is not None for item in lower_deck
            )
            lower_front_clearance_inches = (
                top_deck_overhang_inches
                + max(margin_inches, MARGIN_BETWEEN_SHEDS_INCHES)
                if has_lower_items
                else 0.0
            )
    for item in undecided:
        label = str(
            getattr(item, "serial", None)
            or getattr(item, "name", None)
            or getattr(item, "part_name", None)
            or f"Item {item.pk}"
        )
        unplaced.append(label)
    highest_point = None
    if tallest_shed:
        inches_total = tallest_shed["height_inches"]
        highest_point = {
            "label": tallest_shed["item_label"],
            "deck_label": (
                "top deck" if tallest_shed["deck_name"] == "top" else "lower deck"
            ),
            "height_inches": inches_total,
            "height_feet": inches_total // 12,
            "height_remainder_inches": inches_total % 12,
        }
        alert = get_height_alert(inches_total, height_settings)
        if alert:
            height_alerts.append(
                {
                    **tallest_shed,
                    "item_label": tallest_shed["item_label"],
                    "deck_label": highest_point["deck_label"],
                    "height_inches": inches_total,
                    "height_feet": inches_total // 12,
                    "height_remainder_inches": inches_total % 12,
                    "ground_height_inches": inches_total,
                    **alert,
                }
            )
    return {
        "clamp_allowance_inches": clamp_inches,
        "margin_allowance_inches": margin_inches,
        "minimum_gap_inches": MARGIN_BETWEEN_SHEDS_INCHES,
        "decks": decks,
        "unplaced": unplaced,
        "height_alerts": height_alerts,
        "overhang_alerts": overhang_alerts,
        "highest_point": highest_point,
        "ground_height_inches": tallest_shed["height_inches"] if tallest_shed else None,
        "ground_height_feet": (
            tallest_shed["height_inches"] // 12 if tallest_shed else None
        ),
        "ground_height_remainder_inches": (
            tallest_shed["height_inches"] % 12 if tallest_shed else None
        ),
        "ground_height_shed": tallest_shed,
    }


def _nonnegative_dimension(value):
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return 0
    return int(number) if number.is_finite() and number >= 0 else 0

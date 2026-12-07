"""Read-only, schematic geometry for the load review visualization."""

from decimal import Decimal, InvalidOperation, ROUND_CEILING

from delivery.constraints import (
    CLAMP_LENGTH_INCHES,
    MARGIN_BETWEEN_SHEDS_INCHES,
    NED_EAVES_INCHES,
)
from delivery.services.shed_heights import get_height_alert, get_height_settings
from inventory.models import ExtraLoadItem, Shed, ShedShipmentPart, ShadeStructure

DECK_LENGTHS = {"top": Decimal("10"), "lower": Decimal("43")}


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


def build_load_visualization(top_deck, lower_deck, undecided, item_configs=None):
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
    clamp_inches = _nonnegative_dimension(
        defaults.get("clamp_length_inches", default_clamps)
    )
    height_settings = get_height_settings()
    from delivery.services.load_planner import _build_base_height_map

    base_heights = _build_base_height_map()
    decks = []
    unplaced = []
    height_alerts = []
    overhang_alerts = []
    highest_point = None
    for deck_name, items in (("top", top_deck), ("lower", lower_deck)):
        position = 0.0
        raw_used = 0.0
        allowance_total_inches = 0.0
    has_sheds = any(
        isinstance(item, Shed)
        for items in (top_deck, lower_deck, undecided)
        for item in items
    )
    height_settings = get_height_settings() if has_sheds else {}
    from delivery.services.load_planner import _build_base_height_map

    base_heights = _build_base_height_map() if has_sheds else {}
    decks = []
    unplaced = []
    height_alerts = []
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
        measurable_ids = {id(entry[0]) for entry in measurable_items if entry[1] is not None}
        for item_index, item in enumerate(items):
            length, width = _dimensions(item)
            label = str(getattr(item, "serial", None) or getattr(item, "name", None) or
                        getattr(item, "part_name", None) or f"Item {item.pk}")
            if length is None:
                unplaced.append(f"{label} (length unavailable)")
                continue
            item_key = f"shed_{getattr(item, 'pk', '')}"
            item_config = item_configs.get(item_key, {})
            front_eaves_inches = (
                eaves_per_side_inches if bool(getattr(item, "NED", False)) else 0
            )
            rear_eaves_inches = front_eaves_inches
            eaves_inches = front_eaves_inches + rear_eaves_inches
            item_clamp_inches = clamp_inches if item_config.get("clamps_required") else 0
            has_following_item = any(id(candidate) in measurable_ids for candidate in items[item_index + 1 :])
            margin_after_inches = margin_inches if has_following_item else 0
            loaded_length = length + (eaves_inches + item_clamp_inches + margin_after_inches) / 12
            is_first_lower_item = deck_name == "lower" and not boxes
            top_overhang_before_inches = (
                top_deck_overhang_inches if is_first_lower_item else 0
            )
            clearance_before_inches = (
                max(margin_inches, MARGIN_BETWEEN_SHEDS_INCHES)
                if is_first_lower_item
                else 0
            )
            allocated_length = loaded_length + (
                top_overhang_before_inches + clearance_before_inches
            ) / 12
            allowance_inches = eaves_inches + item_clamp_inches + margin_after_inches
            box_data = {
                    "label": label,
                    "kind": _kind(item),
                    "id": getattr(item, "pk", None),
                    "length": length,
                    "eaves_inches": eaves_inches,
                    "front_eaves_inches": front_eaves_inches,
                    "rear_eaves_inches": rear_eaves_inches,
                    "top_deck_overhang_inches": top_overhang_before_inches,
                    "front_clearance_inches": clearance_before_inches,
                    "allocated_length": allocated_length,
                    "clamp_inches": item_clamp_inches,
                    "margin_inches": margin_after_inches,
                    "allowance_inches": allowance_inches,
                    "loaded_length": loaded_length,
                    "width": width,
                    "x": position,
                    "beyond_deck": position + loaded_length > float(DECK_LENGTHS[deck_name]),
                    "clamps_required": bool(item_config.get("clamps_required")),
                }
            # Only the physical item and its eaves count as cargo overhang.
            # Clamp and spacing allowances affect placement but are not cargo.
            # Eaves are split across the shed ends; only the rear half extends
            # the position of this item's trailing edge.
            physical_end = position + length + eaves_inches / 24
            trailer_end = (float(DECK_LENGTHS["top"]) if deck_name == "lower" else 0) + physical_end
            trailer_length = sum(float(value) for value in DECK_LENGTHS.values())
            if trailer_end > trailer_length:
                overhang_inches = int(
                    (Decimal(str(trailer_end - trailer_length)) * Decimal(12)).to_integral_value(
                        rounding=ROUND_CEILING
                    )
                )
                overhang_alerts.append(
                    {
                        "item_label": label,
                        "deck_label": "top deck" if deck_name == "top" else "lower deck",
                        "overhang_inches": overhang_inches,
                        "overhang_feet": overhang_inches // 12,
                        "overhang_remainder_inches": overhang_inches % 12,
                    }
                )
            if isinstance(item, Shed):
                from delivery.validators import get_shed_planning_height

                is_kit = bool(item.is_kit and item.kit_width and item.kit_length)
                display_width = item.kit_width if is_kit else item.width
                display_length = item.kit_length if is_kit else item.length

                overall_height_inches = int(
                    "x": position + front_eaves_inches / 12,
                    "beyond_deck": position + loaded_length > float(DECK_LENGTHS[deck_name]),
                    "clamps_required": bool(item_config.get("clamps_required")),
                }
            if isinstance(item, Shed):
                from delivery.validators import get_shed_ground_height, get_shed_planning_height

                shed_height_inches = int(
                    (
                        get_shed_planning_height(
                            item, height_settings=height_settings, base_heights=base_heights
                        )
                        * Decimal(12)
                    ).quantize(Decimal("1"))
                )
                deck_height_inches = 54 if deck_name == "top" else 34
                ground_height_inches = overall_height_inches + deck_height_inches
                if highest_point is None or ground_height_inches > highest_point["height_inches"]:
                    highest_point = {
                        "label": label,
                        "deck_label": "top deck" if deck_name == "top" else "lower deck",
                        "height_inches": ground_height_inches,
                        "height_feet": ground_height_inches // 12,
                        "height_remainder_inches": ground_height_inches % 12,
                overall_height_inches = int(
                    (get_shed_ground_height(
                        item, deck_name, height_settings=height_settings, base_heights=base_heights
                    ) * Decimal(12)).quantize(Decimal("1"))
                )
                deck_height_inches = overall_height_inches - shed_height_inches
                if tallest_shed is None or overall_height_inches > tallest_shed["height_inches"]:
                    tallest_shed = {
                        "item_label": label,
                        "height_inches": overall_height_inches,
                        "shed_height_inches": shed_height_inches,
                        "deck_height_inches": deck_height_inches,
                        "deck_name": deck_name,
                        "shed_id": item.pk,
                        "has_height_override": item.overall_height_override_inches is not None,
                        "height_override_note": item.height_override_note,
                    }
                box_data.update(
                    {
                        "shed_id": item.pk,
                        "shed_style": item.get_style_display(),
                        "shed_size": f"{display_width} x {display_length} ft",
                        "overall_height_inches": overall_height_inches,
                        "overall_height_feet": overall_height_inches // 12,
                        "overall_height_remainder_inches": overall_height_inches % 12,
                        "height_override_note": item.height_override_note,
                        "has_height_override": item.overall_height_override_inches is not None,
                        "height_alert": get_height_alert(overall_height_inches, height_settings),
                    }
                )
                if box_data["height_alert"]:
                    height_alerts.append(
                        {
                            "item_label": label,
                            "deck_label": "top deck" if deck_name == "top" else "lower deck",
                            "height_inches": overall_height_inches,
                            "height_feet": overall_height_inches // 12,
                            "height_remainder_inches": overall_height_inches % 12,
                            "shed_id": item.pk,
                            "has_height_override": item.overall_height_override_inches is not None,
                            "height_override_note": item.height_override_note,
                            **box_data["height_alert"],
                        }
                    )
                        "shed_size": (
                            f"{width:g} x {length:g} ft" if width else f"{length:g} ft long"
                        ),
                        "shed_height_inches": shed_height_inches,
                        "deck_height_inches": deck_height_inches,
                        "ground_height_inches": overall_height_inches,
                        "height_override_note": item.height_override_note,
                        "has_height_override": item.overall_height_override_inches is not None,
                        "height_alert": None,
                    }
                )

            boxes.append(box_data)
            raw_used += length
            allowance_total_inches += allowance_inches
            position += loaded_length
        decks.append(
            {
                "name": deck_name,
                "leading_clearance_inches": leading_clearance_inches,
                "top_deck_overhang_inches": top_deck_overhang_inches if deck_name == "lower" else 0,
                "length": float(DECK_LENGTHS[deck_name]),
                "used": position,
                "raw_used": raw_used,
                "allowance_inches": allowance_total_inches,
                "boxes": boxes,
            }
        )
        if deck_name == "top":
            top_deck_overhang_inches = max(
                0.0, (position - float(DECK_LENGTHS["top"])) * 12
            )
            has_lower_items = any(_dimensions(item)[0] is not None for item in lower_deck)
            lower_front_clearance_inches = (
                top_deck_overhang_inches + max(margin_inches, MARGIN_BETWEEN_SHEDS_INCHES)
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
        if isinstance(item, Shed):
            from delivery.validators import get_shed_planning_height

            inches_total = int(
                (
                    get_shed_planning_height(
                        item, height_settings=height_settings, base_heights=base_heights
                    )
                    * Decimal(12)
                ).quantize(Decimal("1"))
            )
            alert = get_height_alert(inches_total, height_settings)
            if alert:
                height_alerts.append(
                    {
                        "item_label": label,
                        "deck_label": "not on a deck",
                        "height_inches": inches_total,
                        "height_feet": inches_total // 12,
                        "height_remainder_inches": inches_total % 12,
                        "shed_id": item.pk,
                        "has_height_override": item.overall_height_override_inches is not None,
                        "height_override_note": item.height_override_note,
                        **alert,
                    }
                )
    if tallest_shed:
        inches_total = tallest_shed["height_inches"]
        alert = get_height_alert(inches_total, height_settings)
        if alert:
            height_alerts.append(
                {
                    **tallest_shed,
                    "height_feet": inches_total // 12,
                    "height_remainder_inches": inches_total % 12,
                    **alert,
                }
            )
    return {
        "decks": decks,
        "unplaced": unplaced,
        "height_alerts": height_alerts,
        "overhang_alerts": overhang_alerts,
        "highest_point": highest_point,
        "ground_height_inches": tallest_shed["height_inches"] if tallest_shed else None,
        "ground_height_feet": tallest_shed["height_inches"] // 12 if tallest_shed else None,
        "ground_height_remainder_inches": tallest_shed["height_inches"] % 12 if tallest_shed else None,
        "ground_height_shed": tallest_shed,
    }


def _nonnegative_dimension(value):
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return 0
    return int(number) if number.is_finite() and number >= 0 else 0



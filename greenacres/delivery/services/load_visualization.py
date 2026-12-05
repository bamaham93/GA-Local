"""Read-only, schematic geometry for the load review visualization."""

from decimal import Decimal, InvalidOperation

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
    for deck_name, items in (("top", top_deck), ("lower", lower_deck)):
        position = 0.0
        raw_used = 0.0
        allowance_total_inches = 0.0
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
            eaves_inches = 2 * eaves_per_side_inches if bool(getattr(item, "NED", False)) else 0
            item_clamp_inches = clamp_inches if item_config.get("clamps_required") else 0
            has_following_item = any(id(candidate) in measurable_ids for candidate in items[item_index + 1 :])
            margin_after_inches = margin_inches if has_following_item else 0
            loaded_length = length + (eaves_inches + item_clamp_inches + margin_after_inches) / 12
            allowance_inches = eaves_inches + item_clamp_inches + margin_after_inches
            box_data = {
                    "label": label,
                    "kind": _kind(item),
                    "id": getattr(item, "pk", None),
                    "length": length,
                    "eaves_inches": eaves_inches,
                    "clamp_inches": item_clamp_inches,
                    "margin_inches": margin_after_inches,
                    "allowance_inches": allowance_inches,
                    "loaded_length": loaded_length,
                    "width": width,
                    "x": position,
                    "beyond_deck": position + loaded_length > float(DECK_LENGTHS[deck_name]),
                    "clamps_required": bool(item_config.get("clamps_required")),
                }
            if isinstance(item, Shed):
                from delivery.validators import get_shed_planning_height

                overall_height_inches = int(
                    (
                        get_shed_planning_height(
                            item, height_settings=height_settings, base_heights=base_heights
                        )
                        * Decimal(12)
                    ).quantize(Decimal("1"))
                )
                box_data.update(
                    {
                        "shed_id": item.pk,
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
                            "height_inches": overall_height_inches,
                            "height_feet": overall_height_inches // 12,
                            "height_remainder_inches": overall_height_inches % 12,
                            "shed_id": item.pk,
                            "has_height_override": item.overall_height_override_inches is not None,
                            "height_override_note": item.height_override_note,
                            **box_data["height_alert"],
                        }
                    )
            boxes.append(box_data)
            raw_used += length
            allowance_total_inches += allowance_inches
            position += loaded_length
        decks.append(
            {
                "name": deck_name,
                "length": float(DECK_LENGTHS[deck_name]),
                "used": position,
                "raw_used": raw_used,
                "allowance_inches": allowance_total_inches,
                "boxes": boxes,
            }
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
                        "height_inches": inches_total,
                        "height_feet": inches_total // 12,
                        "height_remainder_inches": inches_total % 12,
                        "shed_id": item.pk,
                        "has_height_override": item.overall_height_override_inches is not None,
                        "height_override_note": item.height_override_note,
                        **alert,
                    }
                )
    return {"decks": decks, "unplaced": unplaced, "height_alerts": height_alerts}


def _nonnegative_dimension(value):
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return 0
    return int(number) if number.is_finite() and number >= 0 else 0


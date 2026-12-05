"""Read-only, schematic geometry for the load review visualization."""

from decimal import Decimal, InvalidOperation

from delivery.constraints import (
    CLAMP_LENGTH_INCHES,
    MARGIN_BETWEEN_SHEDS_INCHES,
    NED_EAVES_INCHES,
)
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
    decks = []
    unplaced = []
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
            boxes.append(
                {
                    "label": label,
                    "kind": _kind(item),
                    "length": length,
                    "eaves_inches": eaves_inches,
                    "clamp_inches": item_clamp_inches,
                    "margin_inches": margin_after_inches,
                    "allowance_inches": allowance_inches,
                    "loaded_length": loaded_length,
                    "width": width,
                    "x": position,
                    "beyond_deck": position + loaded_length > float(DECK_LENGTHS[deck_name]),
                }
            )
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
        unplaced.append(
            str(getattr(item, "serial", None) or getattr(item, "name", None) or
                getattr(item, "part_name", None) or f"Item {item.pk}")
        )
    return {"decks": decks, "unplaced": unplaced}


def _nonnegative_dimension(value):
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return 0
    return int(number) if number.is_finite() and number >= 0 else 0


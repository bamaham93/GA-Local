"""Read-only, schematic geometry for the load review visualization."""

from decimal import Decimal, InvalidOperation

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


def build_load_visualization(top_deck, lower_deck, undecided):
    """Represent the displayed deck order; positions are illustrative, not saved."""
    decks = []
    unplaced = []
    for deck_name, items in (("top", top_deck), ("lower", lower_deck)):
        position = 0.0
        boxes = []
        for item in items:
            length, width = _dimensions(item)
            label = str(getattr(item, "serial", None) or getattr(item, "name", None) or
                        getattr(item, "part_name", None) or f"Item {item.pk}")
            if length is None:
                unplaced.append(f"{label} (length unavailable)")
                continue
            boxes.append(
                {
                    "label": label,
                    "kind": _kind(item),
                    "length": length,
                    "width": width,
                    "x": position,
                    "beyond_deck": position + length > float(DECK_LENGTHS[deck_name]),
                }
            )
            position += length
        decks.append(
            {
                "name": deck_name,
                "length": float(DECK_LENGTHS[deck_name]),
                "used": position,
                "boxes": boxes,
            }
        )
    for item in undecided:
        unplaced.append(
            str(getattr(item, "serial", None) or getattr(item, "name", None) or
                getattr(item, "part_name", None) or f"Item {item.pk}")
        )
    return {"decks": decks, "unplaced": unplaced}

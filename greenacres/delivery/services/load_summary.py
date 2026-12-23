"""Load figures shared by the Load List, the Loading Guide and load emails."""

from inventory.models import ShadeStructure, ShedShipmentPart


def load_footprint(load):
    """Nominal width and length used by the Contents cards, not loaded geometry."""
    widths, lengths = [0], [0]
    for items in (
        load.shed_set.all(),
        load.shade_structures.all(),
        load.shed_shipment_parts.all(),
    ):
        for item in items:
            if getattr(item, "contained_in_shed_id", None) or (
                isinstance(item, ShedShipmentPart) and not item.on_deck
            ):
                continue
            kit = isinstance(item, ShadeStructure) and item.kit
            try:
                width = int(item.kit_width if kit and item.kit_width else item.width)
                length = int(
                    item.kit_length if kit and item.kit_length else item.length
                )
            except (TypeError, ValueError):
                continue
            widths.append(width)
            lengths.append(length)
    for item in load.extra_load_items.all():
        if not item.on_deck:
            continue
        for value, target in ((item.width, widths), (item.length, lengths)):
            try:
                target.append(int(float(value)))
            except (TypeError, ValueError, OverflowError):
                pass
    return max(widths), sum(lengths)

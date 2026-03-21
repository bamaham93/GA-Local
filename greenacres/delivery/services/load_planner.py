from decimal import Decimal

TOP_DECK_LENGTH = Decimal(10)
LOWER_DECK_LENGTH = Decimal(43)
STANDARD_MARGIN = Decimal("0.5")
NED_MARGIN = Decimal("0.25")
MAX_HEIGHT = Decimal("14.0")


def get_suggestions(unassigned_sheds, top_used, lower_used):
    suggestions = []

    for shed in unassigned_sheds:
        # Use kit dimensions if available, otherwise use shed dimensions
        if shed.is_kit and shed.kit_length:
            length = Decimal(shed.kit_length)
        else:
            length = Decimal(shed.length)
        margin = STANDARD_MARGIN + (NED_MARGIN if shed.NED else Decimal(0))
        effective_length = length + margin

        base_heights = {
            "Cape Cod": Decimal("10.3"),
            "Classic": Decimal("10.11"),
            "A-Frame": Decimal("9.3"),
            "Provincial": Decimal("10.3"),
            "Monterey": Decimal("10.3"),
            "Quaker": Decimal("10.1"),
            "Dutch Barn": Decimal("10.6"),
            "Mini Barn": Decimal("8.0"),
            "AGar": Decimal("10.6"),
            "CGar": Decimal("10.9"),
            "DBGar": Decimal("10.9"),
            "DWGar": Decimal("11.5"),
            "Classic Garage": Decimal("10.11"),
        }
        height = base_heights.get(shed.get_style_display(), Decimal("10.0"))

        if "ridge vent" in (shed.notes or "").lower():
            height += Decimal("0.25")
        if "cupola" in (shed.notes or "").lower():
            height += Decimal("0.5")

        for val in (24, 18, 12, 6):
            if f'{val}" wall raise' in (shed.notes or ""):
                height += Decimal(val) / Decimal(12)
                break

        if height > MAX_HEIGHT:
            continue  # skip overheight suggestions

        if (
            effective_length + top_used <= TOP_DECK_LENGTH
            or effective_length + lower_used <= LOWER_DECK_LENGTH
        ):
            suggestions.append(shed)

    return suggestions

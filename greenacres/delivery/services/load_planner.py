from decimal import Decimal
import re

from delivery.services.shed_heights import get_height_settings
from inventory.models import ShedHeightProfile

TOP_DECK_LENGTH = Decimal(10)
LOWER_DECK_LENGTH = Decimal(43)
MAX_HEIGHT = Decimal("14.0")
DEFAULT_BASE_HEIGHT = Decimal("10.0")
RIDGE_VENT_HEIGHT_ADD = Decimal("0.25")
CUPOLA_HEIGHT_ADD = Decimal("0.5")
DEFAULT_WALL_RAISE_INCHES = 12
_WALL_RAISE_PATTERN = re.compile(r'(\d{1,2})\s*(?:["]|in\.?)\s*wall\s*raise', re.IGNORECASE)


def _get_option_assignments(shed):
    """Return shed option assignments, using prefetched data when available."""
    prefetched = getattr(shed, "_prefetched_objects_cache", None)
    if prefetched is not None and "option_links" in prefetched:
        return prefetched["option_links"]
    return shed.option_links.select_related("option").all()


def _contains_token(token, *values):
    """Case-insensitive token check across one or more text values."""
    normalized_token = (token or "").lower()
    if not normalized_token:
        return False
    for value in values:
        if normalized_token in (value or "").lower():
            return True
    return False


def _wall_raise_inches_from_text(value):
    """Parse wall-raise inches from text like `12" wall raise` or `12 in wall raise`."""
    if not value:
        return None
    match = _WALL_RAISE_PATTERN.search(value)
    if not match:
        return None
    try:
        return int(match.group(1))
    except (TypeError, ValueError):
        return None


def _build_base_height_map():
    """Load base heights keyed by (style, width), with optional style defaults."""
    return {
        (profile.style, profile.width): profile.base_height_ft
        for profile in ShedHeightProfile.objects.all().only("style", "width", "base_height_ft")
    }


def _decimal_inches_height_to_feet(value):
    """
    Convert ft.in style decimal-inch values to decimal feet.

    Examples:
    - 10.11 => 10.9166... ft
    - 10.60 => 10.5 ft
    - 10.03 => 10.25 ft
    """
    amount = Decimal(value)
    amount_text = format(amount, "f")
    whole_text, _, fractional_text = amount_text.partition(".")
    whole_feet = int(whole_text)
    inch_component = int((fractional_text + "00")[:2])
    inch_component = _normalize_tenths_style_inches(inch_component)
    return Decimal(whole_feet) + (Decimal(inch_component) / Decimal(12))


def _normalize_tenths_style_inches(inch_component):
    # Preserve values entered as tenths for inches (e.g. 13.60 for 13'6", 10.30 for 10'3").
    if inch_component > 11 and inch_component % 10 == 0 and (inch_component // 10) <= 11:
        return inch_component // 10
    return inch_component


def _get_wall_raise_inches_from_assignments(shed, assignments, default_inches=None):
    """Resolve wall-raise inches from shed notes and applied option assignments."""
    wall_raise_inches = _wall_raise_inches_from_text(shed.notes)
    for assignment in assignments:
        option = getattr(assignment, "option", None)
        parsed = _wall_raise_inches_from_text(getattr(assignment, "note", ""))
        if parsed is not None:
            wall_raise_inches = max(wall_raise_inches or 0, parsed)
            continue
        if _contains_token(
            "wall raise",
            getattr(option, "name", ""),
            getattr(option, "code", ""),
            getattr(assignment, "note", ""),
        ):
            wall_raise_inches = max(
                wall_raise_inches or 0,
                default_inches if default_inches is not None else DEFAULT_WALL_RAISE_INCHES,
            )
    return wall_raise_inches


def get_suggestions(unassigned_sheds, top_used, lower_used):
    suggestions = []
    base_heights = _build_base_height_map()
    height_settings = get_height_settings()

    for shed in unassigned_sheds:
        # Use kit dimensions if available, otherwise use shed dimensions
        if shed.is_kit and shed.kit_length:
            length = Decimal(shed.kit_length)
        else:
            length = Decimal(shed.length)
        effective_length = length

        base_height = base_heights.get((shed.style, shed.width))
        if base_height is None:
            base_height = base_heights.get((shed.style, None), DEFAULT_BASE_HEIGHT)
        height = _decimal_inches_height_to_feet(base_height)
        ridge_vent_add = Decimal(str(height_settings["ridge_vent_add_inches"])) / Decimal(12)
        cupola_add = Decimal(str(height_settings["cupola_add_inches"])) / Decimal(12)

        assignments = list(_get_option_assignments(shed))

        if _contains_token("ridge vent", shed.notes):
            height += ridge_vent_add
        if _contains_token("cupola", shed.notes):
            height += cupola_add

        has_ridge_vent_option = False
        has_cupola_option = False
        for assignment in assignments:
            option = getattr(assignment, "option", None)
            if _contains_token(
                "ridge vent",
                getattr(option, "name", ""),
                getattr(option, "code", ""),
                getattr(assignment, "note", ""),
            ):
                has_ridge_vent_option = True
            if _contains_token(
                "cupola",
                getattr(option, "name", ""),
                getattr(option, "code", ""),
                getattr(assignment, "note", ""),
            ):
                has_cupola_option = True
            if has_ridge_vent_option and has_cupola_option:
                break
        if has_ridge_vent_option:
            height += ridge_vent_add
        if has_cupola_option:
            height += cupola_add

        wall_raise_inches = _get_wall_raise_inches_from_assignments(
            shed, assignments, int(height_settings["wall_raise_default_inches"])
        )
        if not wall_raise_inches and _contains_token("wall raise", shed.notes):
            wall_raise_inches = int(height_settings["wall_raise_default_inches"])
        if wall_raise_inches:
            height += Decimal(wall_raise_inches) / Decimal(12)
        if (shed.roofing_color or "").lower().startswith("m"):
            height += Decimal(str(height_settings["metal_roof_add_inches"])) / Decimal(12)
        if shed.overall_height_override_inches is not None:
            height = Decimal(shed.overall_height_override_inches) / Decimal(12)

        if height > MAX_HEIGHT:
            continue  # skip overheight suggestions

        if (
            effective_length + top_used <= TOP_DECK_LENGTH
            or effective_length + lower_used <= LOWER_DECK_LENGTH
        ):
            suggestions.append(shed)

    return suggestions


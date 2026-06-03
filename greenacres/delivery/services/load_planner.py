from decimal import Decimal
import re

from inventory.models import ShedHeightProfile

TOP_DECK_LENGTH = Decimal(10)
LOWER_DECK_LENGTH = Decimal(43)
STANDARD_MARGIN = Decimal("0.5")
NED_MARGIN = Decimal("0.25")
MAX_HEIGHT = Decimal("14.0")
DEFAULT_BASE_HEIGHT = Decimal("10.0")
RIDGE_VENT_HEIGHT_ADD = Decimal("0.25")
CUPOLA_HEIGHT_ADD = Decimal("0.5")
_WALL_RAISE_PATTERN = re.compile(r'(\d{1,2})\s*(?:["]|in\.?)\s*wall\s*raise', re.IGNORECASE)


def _get_option_assignments(shed):
    prefetched = getattr(shed, "_prefetched_objects_cache", None)
    if prefetched is not None and "option_links" in prefetched:
        return prefetched["option_links"]
    return shed.option_links.select_related("option").all()


def _contains_token(*values, token):
    normalized_token = (token or "").lower()
    if not normalized_token:
        return False
    for value in values:
        if normalized_token in (value or "").lower():
            return True
    return False


def _wall_raise_inches_from_text(value):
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
    return {
        profile.style: profile.base_height_ft
        for profile in ShedHeightProfile.objects.all().only("style", "base_height_ft")
    }


def get_suggestions(unassigned_sheds, top_used, lower_used):
    suggestions = []
    base_heights = _build_base_height_map()

    for shed in unassigned_sheds:
        # Use kit dimensions if available, otherwise use shed dimensions
        if shed.is_kit and shed.kit_length:
            length = Decimal(shed.kit_length)
        else:
            length = Decimal(shed.length)
        margin = STANDARD_MARGIN + (NED_MARGIN if shed.NED else Decimal(0))
        effective_length = length + margin

        height = Decimal(base_heights.get(shed.style, DEFAULT_BASE_HEIGHT))

        assignments = list(_get_option_assignments(shed))

        if _contains_token(shed.notes, token="ridge vent"):
            height += RIDGE_VENT_HEIGHT_ADD
        if _contains_token(shed.notes, token="cupola"):
            height += CUPOLA_HEIGHT_ADD

        for assignment in assignments:
            option = getattr(assignment, "option", None)
            if _contains_token(
                getattr(option, "name", ""),
                getattr(option, "code", ""),
                getattr(assignment, "note", ""),
                token="ridge vent",
            ):
                height += RIDGE_VENT_HEIGHT_ADD
                break
        for assignment in assignments:
            option = getattr(assignment, "option", None)
            if _contains_token(
                getattr(option, "name", ""),
                getattr(option, "code", ""),
                getattr(assignment, "note", ""),
                token="cupola",
            ):
                height += CUPOLA_HEIGHT_ADD
                break

        wall_raise_inches = _wall_raise_inches_from_text(shed.notes)
        for assignment in assignments:
            option = getattr(assignment, "option", None)
            parsed = _wall_raise_inches_from_text(getattr(assignment, "note", ""))
            if parsed is not None:
                wall_raise_inches = max(wall_raise_inches or 0, parsed)
                continue
            if _contains_token(
                getattr(option, "name", ""),
                getattr(option, "code", ""),
                getattr(assignment, "note", ""),
                token="wall raise",
            ):
                wall_raise_inches = max(wall_raise_inches or 0, 12)
        if wall_raise_inches:
            height += Decimal(wall_raise_inches) / Decimal(12)

        if height > MAX_HEIGHT:
            continue  # skip overheight suggestions

        if (
            effective_length + top_used <= TOP_DECK_LENGTH
            or effective_length + lower_used <= LOWER_DECK_LENGTH
        ):
            suggestions.append(shed)

    return suggestions

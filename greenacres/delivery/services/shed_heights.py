from decimal import Decimal

from django.db import DatabaseError, OperationalError, ProgrammingError

from delivery.constraints import LOWER_DECK_HEIGHT_INCHES, TOP_DECK_HEIGHT_INCHES


DEFAULT_HEIGHT_SETTINGS = {
    "caution_threshold_inches": 144,
    "warning_threshold_inches": 156,
    "danger_threshold_inches": 168,
    "caution_message": "Confirm route and loading clearance for this shed.",
    "warning_message": "Verify the permitted route and overhead clearance.",
    "danger_message": "This shed reaches the configured danger height.",
    "ridge_vent_add_inches": 3,
    "cupola_add_inches": 0,  # cupolas ship unmounted
    "wall_raise_default_inches": 12,
    "metal_roof_add_inches": 0,
    "top_deck_height_inches": TOP_DECK_HEIGHT_INCHES,
    "lower_deck_height_inches": LOWER_DECK_HEIGHT_INCHES,
}


def get_height_settings():
    settings = DEFAULT_HEIGHT_SETTINGS.copy()
    try:
        from delivery.models import LoadRule

        rule = LoadRule.objects.filter(slug="shed-height-limit").first()
        if rule:
            settings.update(
                {
                    key: value
                    for key, value in (rule.config or {}).items()
                    if key in settings and value not in (None, "")
                }
            )
    except (DatabaseError, OperationalError, ProgrammingError):
        pass
    return settings


def get_height_alert(height_inches, settings=None):
    settings = settings or get_height_settings()
    thresholds = [
        ("caution", "info", "Caution"),
        ("warning", "warning", "Warning"),
        ("danger", "danger", "Danger"),
    ]
    active = [
        (key, level, label)
        for key, level, label in thresholds
        if Decimal(str(height_inches)) >= Decimal(str(settings[f"{key}_threshold_inches"]))
    ]
    if not active:
        return None
    key, level, label = active[-1]
    return {
        "key": key,
        "level": level,
        "label": label,
        "message": str(settings[f"{key}_message"]),
    }


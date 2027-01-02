"""Dynamic text tokens supported by Buildsheet text elements."""

from __future__ import annotations

import re

DYNAMIC_TEXT_FIELDS = (
    ("notes", "Buildsheet notes (including custom paint)"),
    ("serial", "Serial"),
    ("customer_code", "Customer code"),
    ("size", "Shed size"),
    ("style", "Style"),
    ("siding_color", "Siding color"),
    ("trim_color", "Trim color"),
    ("window_trim_color", "Window trim color"),
    ("window_box_color", "Window box color"),
    ("window_grid_color", "Window grid color"),
    ("shutter_color", "Shutter color"),
    ("door_color", "Door color"),
    ("roofing_color", "Roofing color"),
    ("door_location", "Door location"),
    ("order_date", "Order date"),
    ("pickup_date", "Pickup date"),
    ("load_number", "Load number"),
    ("reviewer_1_initials", "First reviewer initials"),
    ("reviewer_2_initials", "Second reviewer initials"),
)

_DYNAMIC_TEXT_TOKENS = dict(DYNAMIC_TEXT_FIELDS)
_TOKEN_PATTERN = re.compile(r"\{\{\s*([a-z][a-z0-9_]*)\s*\}\}", re.IGNORECASE)


def dynamic_text_editor_fields() -> list[dict[str, str]]:
    """Return the allow-listed tokens for the layout editor's insert controls."""
    return [
        {"label": label, "token": f"{{{{{key}}}}}"}
        for key, label in DYNAMIC_TEXT_FIELDS
    ]


def _display_value(shed, field_name: str) -> str:
    value = getattr(shed, field_name, None)
    if value in (None, ""):
        return ""
    display_method = getattr(shed, f"get_{field_name}_display", None)
    return str(display_method() if display_method else value).strip()


def _window_box_assignment(shed):
    if not getattr(shed, "pk", None):
        return None
    option_links = getattr(shed, "option_links", None)
    if option_links is None:
        return None
    return option_links.filter(option__name__iexact="Window Box").first()


def _assignment_display_value(assignment, field_name: str) -> str:
    value = getattr(assignment, field_name, None) if assignment else None
    if value in (None, ""):
        return ""
    display_method = getattr(assignment, f"get_{field_name}_display", None)
    return str(display_method() if display_method else value).strip()


def dynamic_text_values(shed) -> dict[str, str]:
    """Build the safe scalar values available to layout text elements."""
    from .custom_paint import buildsheet_notes

    values = {
        "notes": buildsheet_notes(shed),
        "serial": str(getattr(shed, "serial", "") or ""),
        "customer_code": str(getattr(shed, "customer_code", "") or ""),
        "size": "x".join(
            str(value)
            for value in (getattr(shed, "width", ""), getattr(shed, "length", ""))
            if value not in (None, "")
        ),
        "style": _display_value(shed, "style"),
        "siding_color": _display_value(shed, "siding_color"),
        "trim_color": _display_value(shed, "trim_color"),
        "window_trim_color": _display_value(shed, "window_trim_color"),
        "window_box_color": "",
        "window_grid_color": _display_value(shed, "window_grid_color"),
        "shutter_color": _display_value(shed, "shutter_color"),
        "door_color": _display_value(shed, "door_color"),
        "roofing_color": _display_value(shed, "roofing_color"),
        "door_location": _display_value(shed, "door_location"),
        "order_date": "",
        "pickup_date": "",
        "load_number": "",
        "reviewer_1_initials": getattr(shed, "reviewer_1_initials", ""),
        "reviewer_2_initials": getattr(shed, "reviewer_2_initials", ""),
    }

    for field_name in ("order_date", "pickup_date"):
        value = getattr(shed, field_name, None)
        if value:
            values[field_name] = value.strftime("%m/%d/%Y")

    load = getattr(shed, "load", None)
    if load:
        values["load_number"] = str(getattr(load, "load_number", "") or "")

    window_box_assignment = _window_box_assignment(shed)
    values["window_box_color"] = _assignment_display_value(
        window_box_assignment, "color"
    )
    # Older layouts used the Window Box option's grid metadata. Keep that
    # fallback for existing records; the explicit shed-level value wins.
    if not values["window_grid_color"]:
        values["window_grid_color"] = _assignment_display_value(
            window_box_assignment, "window_grid_color"
        )

    return values


def render_dynamic_text(template_text: str, shed) -> str:
    """Replace supported ``{{field_name}}`` tokens with values from ``shed``.

    Unknown tokens are preserved so a typo is visible in the generated sheet
    instead of being silently erased.
    """
    if not template_text:
        return ""

    return substitute_dynamic_text(template_text, dynamic_text_values(shed))


def substitute_dynamic_text(template_text: str, values: dict[str, str]) -> str:
    """Render tokens using a set of shed values already loaded for this page."""

    def replace_token(match: re.Match) -> str:
        key = match.group(1).lower()
        if key not in _DYNAMIC_TEXT_TOKENS:
            return match.group(0)
        return values.get(key, "")

    return _TOKEN_PATTERN.sub(replace_token, str(template_text))

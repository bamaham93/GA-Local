"""Dynamic text tokens supported by Buildsheet text elements."""

from __future__ import annotations

import re


DYNAMIC_TEXT_FIELDS = (
    ("serial", "Serial"),
    ("customer_code", "Customer code"),
    ("size", "Shed size"),
    ("style", "Style"),
    ("siding_color", "Siding color"),
    ("trim_color", "Trim color"),
    ("window_trim_color", "Window trim color"),
    ("window_box_color", "Window box color (from Window Trim Color)"),
    ("shutter_color", "Shutter color"),
    ("door_color", "Door color"),
    ("roofing_color", "Roofing color"),
    ("door_location", "Door location"),
    ("order_date", "Order date"),
    ("pickup_date", "Pickup date"),
    ("load_number", "Load number"),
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


def _has_window_box(shed) -> bool:
    if not getattr(shed, "pk", None):
        return False
    option_links = getattr(shed, "option_links", None)
    if option_links is None:
        return False
    return option_links.filter(option__name__iexact="Window Box").exists()


def dynamic_text_values(shed) -> dict[str, str]:
    """Build the safe scalar values available to layout text elements."""
    values = {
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
        "shutter_color": _display_value(shed, "shutter_color"),
        "door_color": _display_value(shed, "door_color"),
        "roofing_color": _display_value(shed, "roofing_color"),
        "door_location": _display_value(shed, "door_location"),
        "order_date": "",
        "pickup_date": "",
        "load_number": "",
    }

    for field_name in ("order_date", "pickup_date"):
        value = getattr(shed, field_name, None)
        if value:
            values[field_name] = value.strftime("%m/%d/%Y")

    load = getattr(shed, "load", None)
    if load:
        values["load_number"] = str(getattr(load, "load_number", "") or "")

    # Window boxes use the shed's existing window-trim color selection. Keep the
    # text empty when no Window Box option is assigned, or when that color is unset.
    if _has_window_box(shed):
        values["window_box_color"] = values["window_trim_color"]

    return values


def render_dynamic_text(template_text: str, shed) -> str:
    """Replace supported ``{{field_name}}`` tokens with values from ``shed``.

    Unknown tokens are preserved so a typo is visible in the generated sheet
    instead of being silently erased.
    """
    if not template_text:
        return ""

    values = dynamic_text_values(shed)

    def replace_token(match: re.Match) -> str:
        key = match.group(1).lower()
        if key not in _DYNAMIC_TEXT_TOKENS:
            return match.group(0)
        return values.get(key, "")

    return _TOKEN_PATTERN.sub(replace_token, str(template_text))

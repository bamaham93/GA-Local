"""Validation and PDF drawing for buildsheets that define their whole page."""

from math import isfinite

from reportlab.lib.colors import HexColor, black, white
from reportlab.pdfbase.pdfmetrics import stringWidth

from .buildsheet_dormer import draw_dormer
from .buildsheet_floorplan import draw_floorplan
from .buildsheet_logo import draw_logo
from .buildsheet_style import (
    LINE_WIDTH,
    MARK_WIDTH,
    STANDARD_WIDTHS,
    STROKE_KEY,
    default_widths,
    draw_underline,
    font_name,
    style_values,
)
from .buildsheet_text import dynamic_text_values, substitute_dynamic_text
from .custom_paint import (
    buildsheet_notes,
    custom_paints,
    draw_notes,
    draw_vertical_code,
    has_notes_token,
)
from .models import Shed, ShedOption

NATIVE_FORMAT = "native-v1"
PAGE_WIDTH, PAGE_HEIGHT = 612, 792
MARKS = ("circle", "filled", "outline")
RULE_FIELDS = (
    "style",
    "siding_painted",
    "lp_smart_siding",
    "NED",
    "siding_color",
    "trim_color",
    "shutter_color",
    "door_color",
    "window_trim_color",
    "window_grid_color",
    "roofing_color",
    "door_location",
)


def is_native(data):
    return isinstance(data, dict) and data.get("format") == NATIVE_FORMAT


def rule_fields():
    fields = []
    for name in RULE_FIELDS:
        field = Shed._meta.get_field(name)
        choices = field.flatchoices
        if field.get_internal_type() == "BooleanField":
            choices = [(True, "Yes"), (False, "No")]
        fields.append(
            {
                "name": name,
                "label": str(field.verbose_name).capitalize(),
                "choices": [
                    {"value": str(value), "label": str(label)}
                    for value, label in choices
                    if value not in ("", None)
                ],
            }
        )
    return fields


def _string(value, limit=250):
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError(
            f"Labels and rule values must be text of at most {limit} characters."
        )
    return value


def _number(value, minimum, maximum):
    if (
        type(value) not in (int, float)
        or not minimum <= value <= maximum
        or not isfinite(value)
    ):
        raise ValueError(
            f"Dimensions and positions must be between {minimum} and {maximum} points."
        )
    return value


def _choice(value, choices):
    if value not in choices:
        raise ValueError("Invalid element or mark style.")
    return value


def validate_native(data):
    """Return a normalized document with geometry and feature references checked."""
    elements = data.get("elements") if is_native(data) else None
    if not isinstance(elements, list) or len(elements) > 150:
        raise ValueError(
            "A generated layout must contain a list of up to 150 elements."
        )
    choices = {
        field["name"]: {choice["value"] for choice in field["choices"]}
        for field in rule_fields()
    }
    referenced_options = set()
    default_groups = set()

    def mark_rule(raw, default_mark):
        if not isinstance(raw, dict):
            raise ValueError("Invalid selection rule.")
        option_ids = raw.get("option_ids", [])
        if not isinstance(option_ids, list) or any(
            type(pk) is not int or not 0 < pk < 2**63 for pk in option_ids
        ):
            raise ValueError("Select valid shed options.")
        referenced_options.update(option_ids)
        field = _string(raw.get("field", ""), 40)
        values = raw.get("values", [raw.get("value", "")]) if field else []
        if not isinstance(values, list) or (field and not values) or len(values) > 100:
            raise ValueError("Select at least one valid value for the shed field.")
        values = [_string(value, 40) for value in values]
        if field and any(value not in choices.get(field, ()) for value in values):
            raise ValueError("Select a valid value for the shed field.")
        default = raw.get("default", False)
        if type(default) is not bool:
            raise ValueError("Invalid default selection.")
        group = _string(raw.get("group", ""), 60).strip().lower()
        if default and group:
            if group in default_groups:
                raise ValueError(
                    f"Selection group '{group}' has more than one default."
                )
            default_groups.add(group)
        return {
            "mark": _choice(raw.get("mark", default_mark), MARKS),
            "option_ids": list(dict.fromkeys(option_ids)),
            "field": field,
            "value": values[0] if values else "",
            "values": list(dict.fromkeys(values)),
            "default": default,
            "group": group,
        }

    normalized = []
    for raw in elements:
        if not isinstance(raw, dict):
            raise ValueError("Invalid layout element.")
        kind = _choice(
            raw.get("type"),
            ("text", "box", "option", "table", "floorplan", "dormer", "logo"),
        )
        width = _number(raw.get("w"), 8, PAGE_WIDTH)
        height = _number(raw.get("h"), 8, PAGE_HEIGHT)
        element = {
            "type": kind,
            "x": _number(raw.get("x"), 0, PAGE_WIDTH - width),
            "y": _number(raw.get("y"), 0, PAGE_HEIGHT - height),
            "w": width,
            "h": height,
        }
        if kind in {"floorplan", "dormer", "logo"}:
            normalized.append(element)
            continue
        element.update(style_values(raw))
        if kind == "table":
            for axis in ("rows", "columns"):
                labels = raw.get(axis)
                if not isinstance(labels, list) or not 1 <= len(labels) <= 24:
                    raise ValueError(
                        "Each table must have between 1 and 24 rows and columns."
                    )
                element[axis] = [_string(label, 120) for label in labels]
            element["text"] = _string(raw.get("text", ""), 120)
            cells = raw.get("cells", {})
            valid_keys = {
                f"{row}:{column}"
                for row in range(len(element["rows"]))
                for column in range(len(element["columns"]))
            }
            if not isinstance(cells, dict) or cells.keys() - valid_keys:
                raise ValueError("A marked cell must be inside its table.")
            element["cells"] = {
                key: mark_rule(rule, "filled") for key, rule in cells.items()
            }
        else:
            element.update(
                text=_string(raw.get("text", "")),
                font_size=_number(raw.get("font_size", 12), 6, 48),
            )
            if kind == "box":
                element["style"] = _choice(
                    raw.get("style", "outline"), ("outline", "filled")
                )
            if kind == "option":
                element["rule"] = mark_rule(raw.get("rule", {}), "circle")
        normalized.append(element)

    existing = set(
        ShedOption.objects.filter(pk__in=referenced_options).values_list(
            "pk", flat=True
        )
    )
    if referenced_options - existing:
        raise ValueError(
            "One or more selection rules reference a shed option that no longer exists."
        )
    result = {"format": NATIVE_FORMAT, "elements": normalized}
    if defaults := default_widths(data.get("defaults", {})):
        result["defaults"] = defaults
    return result


def _rules(elements):
    for index, element in enumerate(elements):
        if element["type"] == "option":
            yield (index, None), element["rule"]
        if element["type"] == "table":
            # Row-major order makes group precedence independent of edit order.
            for row in range(len(element["rows"])):
                for column in range(len(element["columns"])):
                    key = f"{row}:{column}"
                    if key in element["cells"]:
                        yield (index, key), element["cells"][key]


def selected_marks(elements, shed):
    """Use the first matching rule per group, or its default if none match."""
    options = {link.option_id for link in shed.option_links.all()} if shed else set()
    selected, matched_groups, defaults = set(), set(), {}
    for key, rule in _rules(elements):
        option_ids, field, group = rule["option_ids"], rule["field"], rule["group"]
        matches = (
            bool(option_ids or field)
            and (not option_ids or bool(options.intersection(option_ids)))
            and (
                not field
                or (
                    shed is not None
                    and str(getattr(shed, field, ""))
                    in rule.get("values", [rule["value"]])
                )
            )
        )
        if not group:
            if matches or rule["default"]:
                selected.add(key)
        elif matches and group not in matched_groups:
            selected.add(key)
            matched_groups.add(group)
        elif rule["default"] and not matches:
            defaults[group] = key
    selected.update(
        key for group, key in defaults.items() if group not in matched_groups
    )
    return selected


def _label(pdf, text, rect, font_size, *, style, centered=True, ink=black):
    if not text:
        return
    x, y, w, h = rect
    font = font_name(style.get("bold", False), style.get("italic", False))
    lines = text.splitlines()
    longest = max(stringWidth(line, font, 1) for line in lines) or 1
    size = min(font_size, max(1, w - 6) / longest, (h - 2) / (len(lines) * 1.2))
    pdf.setFillColor(ink)
    pdf.setFont(font, size)
    baseline = y + h / 2 + (len(lines) - 1) * size * 0.6 - size * 0.35
    for line in lines:
        if centered:
            pdf.drawCentredString(x + w / 2, baseline, line)
            start = x + w / 2 - stringWidth(line, font, size) / 2
        else:
            pdf.drawString(x + 3, baseline, line)
            start = x + 3
        if style.get("underline", False):
            draw_underline(pdf, line, start, baseline, font, size, ink)
        baseline -= size * 1.2


def _mark(pdf, rect, style):
    x, y, w, h = rect
    inset = min(3, w / 5, h / 5)
    pdf.setStrokeColor(black)
    pdf.setFillColor(black)
    if style == "circle":
        pdf.ellipse(x + inset, y + inset, x + w - inset, y + h - inset)
    else:
        pdf.rect(
            x + inset, y + inset, w - 2 * inset, h - 2 * inset, fill=style == "filled"
        )


def table_paint_columns(element):
    aliases = {"doors": "door", "shutters": "shutter", "roof": "roofing"}
    result = {}
    for column, heading in enumerate(element["columns"]):
        fields = {
            rule["field"].removesuffix("_color")
            for key, rule in element["cells"].items()
            if key.split(":")[1] == str(column)
            and rule.get("field", "").endswith("_color")
        }
        name = heading.lower().replace(" ", "_")
        if len(fields) == 1:
            result[column] = fields.pop()
        elif not fields:
            result[column] = aliases.get(name, name)
    return result


def _table(pdf, element, index, selected, rect, values):
    x, y, width, height = rect
    data_rows, data_columns = element["rows"], element["columns"]
    # Give the left header extra width for labels such as "Burnished Slate".
    header_width = width * min(0.45, 1.6 / (len(data_columns) + 1))
    cell_width = (width - header_width) / len(data_columns)
    cell_height = height / (len(data_rows) + 1)
    for row, heading in enumerate([element["text"], *data_rows]):
        for column, top in enumerate(["", *data_columns]):
            x_offset = 0 if column == 0 else header_width + (column - 1) * cell_width
            cell = (
                x + x_offset,
                y + height - (row + 1) * cell_height,
                cell_width if column else header_width,
                cell_height,
            )
            is_header = row == 0 or column == 0
            key = f"{row - 1}:{column - 1}"
            is_selected = not is_header and (index, key) in selected
            pdf.setFillColor(
                HexColor("#e9ecef") if is_header else black if is_selected else white
            )
            pdf.setStrokeColor(black)
            pdf.rect(*cell, fill=1, stroke=1)
            if is_header:
                _label(
                    pdf,
                    substitute_dynamic_text(top if column else heading, values),
                    cell,
                    10,
                    style=element,
                )
            elif is_selected:
                # Keep a visible wireframe over the selected cell's dark fill.
                pdf.setStrokeColor(black)
                pdf.rect(*cell, fill=0, stroke=1)


def draw_native_page(pdf, data, shed=None):
    """Draw the entire native buildsheet page on letter paper."""
    elements = data["elements"]
    values = dynamic_text_values(shed) if shed else {}
    selected = selected_marks(elements, shed)
    widths = STANDARD_WIDTHS | data.get("defaults", {})
    warnings = []
    has_notes = any(
        has_notes_token(e.get("text", ""))
        for e in elements
        if e["type"] in {"text", "box", "option"}
    )
    if shed and buildsheet_notes(shed) and not has_notes:
        warnings.append("Add the Notes dynamic field to this layout")
    mapped = {
        part
        for e in elements
        if e["type"] == "table"
        for part in table_paint_columns(e).values()
    }
    for part, label, _, code, _ in custom_paints(shed):
        if code and part not in mapped:
            warnings.append(f"Map a color table column for {label}")
    for index, element in enumerate(elements):
        # Each element gets its own graphics state so styles cannot leak.
        pdf.saveState()
        default = widths[MARK_WIDTH if element["type"] == "option" else LINE_WIDTH]
        pdf.setLineWidth(element.get(STROKE_KEY, default))
        if _draw_element(pdf, element, index, shed, selected, values):
            warnings.append("Notes or custom code do not fit the configured area")
        pdf.restoreState()
    if warnings:
        pdf.setFillColor(HexColor("#cc0000"))
        pdf.setFont("Helvetica-Bold", 9)
        pdf.drawString(18, 12, "BUILDSHEET OVERFLOW: " + "; ".join(warnings))
    return warnings


def _draw_element(pdf, element, index, shed, selected, values):
    kind = element["type"]
    rect = (
        element["x"],
        PAGE_HEIGHT - element["y"] - element["h"],
        element["w"],
        element["h"],
    )
    if kind == "floorplan":
        # The floorplan keeps its own linework.
        pdf.setLineWidth(STANDARD_WIDTHS[LINE_WIDTH])
        draw_floorplan(pdf, rect, shed)
        return
    if kind == "dormer":
        draw_dormer(pdf, rect, shed)
        return
    if kind == "logo":
        draw_logo(pdf, rect)
        return
    if kind == "table":
        _table(pdf, element, index, selected, rect, values)
        parts = {part: code for part, _, _, code, _ in custom_paints(shed)}
        x, y, width, height = rect
        header = width * min(0.45, 1.6 / (len(element["columns"]) + 1))
        cell_width = (width - header) / len(element["columns"])
        cell_height = height / (len(element["rows"]) + 1)
        overflow = False
        for column, part in table_paint_columns(element).items():
            if parts.get(part):
                overflow |= draw_vertical_code(
                    pdf,
                    parts[part],
                    (
                        x + header + column * cell_width,
                        y,
                        cell_width,
                        height - cell_height,
                    ),
                )
        return overflow

    label = substitute_dynamic_text(element["text"], values)
    if has_notes_token(element["text"]):
        overflow = draw_notes(pdf, label, rect, element, element["font_size"])
        if kind == "box" and not overflow:
            # Drawn last because the notes clear their own background.
            pdf.setStrokeColor(black)
            pdf.rect(*rect, fill=0)
        return overflow
    ink = black
    if kind == "box":
        filled = element["style"] == "filled"
        pdf.setStrokeColor(black)
        pdf.setFillColor(black)
        pdf.rect(*rect, fill=filled)
        ink = white if filled else black
    elif kind == "option" and (index, None) in selected:
        mark = element["rule"]["mark"]
        _mark(pdf, rect, mark)
        ink = white if mark == "filled" else black
    _label(
        pdf,
        label,
        rect,
        element["font_size"],
        style=element,
        centered=kind != "text",
        ink=ink,
    )

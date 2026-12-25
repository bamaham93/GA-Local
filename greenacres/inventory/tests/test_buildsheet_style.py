import json
from io import BytesIO

import pytest
from django.contrib.auth.models import User
from django.urls import reverse
from inventory.buildsheet_native import (
    NATIVE_FORMAT,
    draw_native_page,
    validate_native,
)
from inventory.buildsheet_style import font_name, style_values
from inventory.buildsheet_tool import Buildsheet
from inventory.models import BuildsheetLayout, Shed
from pypdf import PdfReader
from pypdf.generic import ContentStream
from reportlab.pdfgen.canvas import Canvas

pytestmark = pytest.mark.django_db


def box(**extra):
    return {"type": "box", "x": 20, "y": 20, "w": 200, "h": 30, "text": "Notes"} | extra


def native(*elements):
    return {"format": NATIVE_FORMAT, "elements": list(elements)}


def drawn(pdf_bytes):
    """Return the fonts, line widths and line count used on page one."""
    reader = PdfReader(BytesIO(pdf_bytes))
    page = reader.pages[0]
    fonts = page["/Resources"]["/Font"]
    used, widths, lines = [], [], 0
    for operands, operator in ContentStream(page.get_contents(), reader).operations:
        if operator == b"Tf":
            used.append(str(fonts[operands[0]]["/BaseFont"])[1:])
        elif operator == b"w":
            widths.append(float(operands[0]))
        elif operator == b"l":
            lines += 1
    return used, widths, lines


def render_native(*elements):
    buffer = BytesIO()
    pdf = Canvas(buffer, pagesize=(612, 792))
    draw_native_page(pdf, validate_native(native(*elements)))
    pdf.save()
    return drawn(buffer.getvalue())


@pytest.mark.parametrize(
    "bold,italic,expected",
    [
        (False, False, "Helvetica"),
        (True, False, "Helvetica-Bold"),
        (False, True, "Helvetica-Oblique"),
        (True, True, "Helvetica-BoldOblique"),
    ],
)
def test_native_font_combinations(bold, italic, expected):
    fonts, _, _ = render_native(box(bold=bold, italic=italic))
    assert font_name(bold, italic) == expected
    assert expected in fonts


def test_native_underline_and_stroke_do_not_leak():
    _, plain_widths, plain_lines = render_native(box(), box(y=80))
    _, widths, lines = render_native(
        box(underline=True, stroke_width_pt=3, text="One\nTwo"), box(y=80)
    )
    assert lines == plain_lines + 2
    assert 3 in widths
    # The untouched second box is still drawn with the default width.
    assert widths[-1] == plain_widths[-1] == 0.7


def test_native_table_headings_take_style():
    table = {
        "type": "table",
        "x": 20,
        "y": 100,
        "w": 300,
        "h": 90,
        "text": "Colors",
        "rows": ["White"],
        "columns": ["Siding"],
        "cells": {},
        "bold": True,
        "stroke_width_pt": 2,
    }
    fonts, widths, _ = render_native(table)
    assert "Helvetica-Bold" in fonts
    assert 2 in widths


def test_native_without_style_keys_adds_none():
    assert validate_native(native(box()))["elements"][0].keys() == {
        "type",
        "x",
        "y",
        "w",
        "h",
        "text",
        "font_size",
        "style",
    }


@pytest.mark.parametrize(
    "bad",
    [
        {"bold": "yes"},
        {"italic": 1},
        {"underline": None},
        {"stroke_width_pt": 0},
        {"stroke_width_pt": 6.25},
        {"stroke_width_pt": 1.1},
        {"stroke_width_pt": True},
        {"stroke_width_pt": float("nan")},
        {"stroke_width_pt": "2"},
    ],
)
def test_invalid_styles_rejected(bad):
    with pytest.raises(ValueError):
        style_values(bad)
    with pytest.raises(ValueError):
        validate_native(native(box(**bad)))


@pytest.fixture
def shed():
    return Shed.objects.create(
        serial="LSSTYLE001", width="10", length="16", style="M", status="inv"
    )


def overlay_pdf(shed, elements):
    layout = BuildsheetLayout.objects.create(name="Styled", layout_data=elements)
    return drawn(Buildsheet(shed, layout=layout).generate().getvalue())


def text_element(**extra):
    return {
        "type": "text",
        "anchor": "bottom_left",
        "x": 100,
        "y": 100,
        "w": 400,
        "h": 80,
        "text": "Hello",
    } | extra


def test_overlay_text_keeps_bold_default_and_honours_false(shed):
    fonts, _, _ = overlay_pdf(shed, {"note": text_element()})
    assert "Helvetica-Oblique" not in fonts
    fonts, _, lines = overlay_pdf(
        shed, {"note": text_element(bold=False, italic=True, underline=True)}
    )
    assert "Helvetica-Oblique" in fonts
    assert lines > 0


def test_overlay_serial_field_takes_style(shed):
    serial = {"type": "box", "anchor": "bottom_left", "x": 1825, "y": 2925}
    fonts, _, _ = overlay_pdf(
        shed, {"attr_serial": serial | {"bold": False, "italic": True}}
    )
    assert "Helvetica-Oblique" in fonts


def test_overlay_stroke_width(shed):
    bubble = {"type": "circle", "x": 200, "y": 200, "w": 150, "h": 75}
    _, widths, _ = overlay_pdf(shed, {shed.style: bubble | {"stroke_width_pt": 4}})
    assert 4 in widths


def test_overlay_save_persists_and_rejects_styles(client):
    client.force_login(User.objects.create_user("staff", is_staff=True))
    layout = BuildsheetLayout.objects.create(name="Save", layout_data={})
    url = reverse("buildsheet_layout_save", args=[layout.pk])

    def save(**style):
        return client.post(
            url,
            json.dumps({"layout_data": {"note": text_element(**style)}}),
            content_type="application/json",
        )

    assert save(bold=False, stroke_width_pt=1.25).status_code == 200
    layout.refresh_from_db()
    assert layout.layout_data["note"]["bold"] is False
    assert layout.layout_data["note"]["stroke_width_pt"] == 1.25

    assert save(stroke_width_pt=99).status_code == 400
    layout.refresh_from_db()
    assert layout.layout_data["note"]["stroke_width_pt"] == 1.25
    assert layout.audit_logs.count() == 1


def marked_option(**extra):
    return box(type="option", rule={"default": True}, **extra)


def layout_widths(*elements, **defaults):
    buffer = BytesIO()
    pdf = Canvas(buffer, pagesize=(612, 792))
    draw_native_page(
        pdf, validate_native({**native(*elements), "defaults": defaults})
    )
    pdf.save()
    return drawn(buffer.getvalue())[1]


def test_option_marks_are_thicker_than_other_lines_by_default():
    assert render_native(marked_option(), box(y=80))[1][-2:] == [2, 0.7]


def test_a_sheet_can_set_its_own_line_defaults():
    elements = marked_option(), box(y=80), marked_option(y=140, stroke_width_pt=4)
    assert layout_widths(*elements, mark_width_pt=3)[-3:] == [3, 0.7, 4]
    assert layout_widths(*elements, line_width_pt=1.5)[-3:] == [2, 1.5, 4]


def test_line_defaults_are_kept_only_when_set():
    assert "defaults" not in validate_native({**native(box()), "defaults": {}})
    saved = validate_native({**native(box()), "defaults": {"mark_width_pt": 3}})
    assert saved["defaults"] == {"mark_width_pt": 3}


@pytest.mark.parametrize(
    "bad", [[], None, {"mark_width_pt": 7}, {"mark_width_pt": "2"}, {"other": 1}]
)
def test_bad_line_defaults_are_refused(bad):
    with pytest.raises(ValueError):
        validate_native({**native(box()), "defaults": bad})

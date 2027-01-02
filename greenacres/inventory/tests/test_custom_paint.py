"""Dec. 26 #686 addendum. Synthetic order data only; never send email."""

import json
from datetime import date
from io import BytesIO
from types import SimpleNamespace

import pytest
from django.contrib.auth.models import User
from django.urls import reverse
from inventory.buildsheet_native import validate_native
from inventory.buildsheet_tool import Buildsheet
from inventory.custom_paint import buildsheet_notes, draw_vertical_code, wrapped_lines
from inventory.forms import ShedForm
from inventory.models import BuildsheetLayout, Shed, TruckLoad
from inventory.services.order_release import release_load
from inventory.services.order_spec import build_order_spec, spec_fingerprint
from pypdf import PdfReader
from reportlab.pdfgen.canvas import Canvas

pytestmark = [pytest.mark.django_db, pytest.mark.fast]


@pytest.fixture
def shed():
    return Shed.objects.create(
        serial="PAINTTEST",
        width="10",
        length="16",
        style="AFram",
        status="toord",
        siding_color="custom",
        siding_custom_paint_code=" SW/7005-A.2 ",
        siding_custom_paint_name="Pure white (shop mix)",
        trim_color="custom",
        trim_custom_paint_code="Vendor: B-42",
        trim_custom_paint_name="Warm trim",
        door_color="Whi",
        roofing_color="CGray",
        notes="Keep manual instructions.\nHinge left.",
    )


def pdf_text(data):
    return "\n".join(p.extract_text() for p in PdfReader(BytesIO(data)).pages)


def native_layout(**extra):
    return validate_native(
        {
            "format": "native-v1",
            "elements": [
                {
                    "type": "table",
                    "x": 40,
                    "y": 100,
                    "w": 300,
                    "h": 280,
                    "text": "Colors",
                    "rows": ["White", "Black"],
                    "columns": ["Trim", "Siding"],
                    "cells": {},
                },
                {
                    "type": "text",
                    "x": 30,
                    "y": 500,
                    "w": 550,
                    "h": 220,
                    "text": "{{ notes }}",
                    "font_size": 10,
                    **extra,
                },
            ],
        }
    )


def test_form_preserves_free_text_exactly_and_accepts_blank(shed):
    form = ShedForm(instance=shed)
    for suffix in ("code", "name"):
        field = form.fields[f"siding_custom_paint_{suffix}"]
        assert field.clean("  ACME #1 / 23; blue!  ") == "  ACME #1 / 23; blue!  "
        assert field.clean("") == ""
    shed.refresh_from_db()
    assert shed.siding_custom_paint_code == " SW/7005-A.2 "
    assert "Siding custom paint color code" in form.as_p()


def test_derived_notes_do_not_mutate_or_duplicate_manual_notes(shed):
    notes = buildsheet_notes(shed)
    assert notes.startswith(shed.notes)
    assert notes.count("Siding: Custom paint") == 1
    assert notes.count("Trim: Custom paint") == 1
    assert notes == buildsheet_notes(shed)
    shed.notes = notes
    assert buildsheet_notes(shed) == notes
    shed.notes = "Manual"
    shed.siding_custom_paint_code = ""
    shed.siding_custom_paint_name = ""
    assert "Siding:" not in buildsheet_notes(shed)
    shed.trim_color = "Whi"
    assert buildsheet_notes(shed) == "Manual"


def test_verification_and_fingerprint_change_with_each_identification(shed, client):
    user = User.objects.create_user("paint-checker", is_staff=True)
    client.force_login(user)
    old = spec_fingerprint(shed)
    for field in (
        "siding_custom_paint_code",
        "siding_custom_paint_name",
        "trim_custom_paint_name",
    ):
        setattr(shed, field, getattr(shed, field) + " revised")
        assert spec_fingerprint(shed) != old
        old = spec_fingerprint(shed)
    shed.save()
    response = client.get(reverse("order_verification", args=[shed.pk]))
    assert response.status_code == 200
    assert "Pure white (shop mix) revised" in response.content.decode()
    assert "Vendor: B-42" in " ".join(build_order_spec(shed)[0].details)


def test_legacy_and_native_pdf_have_bold_clockwise_codes_and_notes(shed):
    for layout in (None, SimpleNamespace(layout_data=native_layout())):
        pdf = Buildsheet(shed, layout=layout).generate().getvalue()
        reader = PdfReader(BytesIO(pdf))
        assert len(reader.pages) == 1
        text = pdf_text(pdf)
        assert "Keep manual instructions." in text
        assert text.count("Siding: Custom paint") == 1
        assert text.count("Trim: Custom paint") == 1
        content = reader.pages[0].get_contents().get_data()
        assert b"0 -1 1 0" in content  # clockwise: top of column to bottom
        seen = []

        def visit(text, cm, tm, font, size, seen=seen):
            if text.strip() in {"SW/7005-A.2", "Vendor: B-42"}:
                seen.append((text.strip(), cm, str(font.get("/BaseFont"))))

        reader.pages[0].extract_text(visitor_text=visit)
        vertical = [v for v in seen if v[1][1] == -1]
        assert len(vertical) == 2
        assert all("Bold" in v[2] for v in vertical)
        by_code = {v[0]: v[1][4] for v in vertical}
        # Existing table has siding first; native fixture intentionally reverses it.
        assert (by_code["SW/7005-A.2"] < by_code["Vendor: B-42"]) == (layout is None)


def test_wrapping_preserves_explicit_breaks_and_unbroken_codes():
    text = "first\n\n" + "Q" * 200
    lines = wrapped_lines(text, "Helvetica", 10, 100)
    assert lines[:2] == ["first", ""]
    assert "".join(lines[2:]) == "Q" * 200
    from reportlab.pdfbase.pdfmetrics import stringWidth

    assert all(stringWidth(line, "Helvetica", 10) <= 100 for line in lines)


def test_overflow_is_visible_complete_in_preview_and_blocks_release(shed):
    shed.notes = "very long instruction " * 100 + "LAST INSTRUCTION"
    shed.save()
    layout = SimpleNamespace(layout_data=native_layout(h=24))
    for selected in (None, layout):
        sheet = Buildsheet(shed, layout=selected)
        data = sheet.generate().getvalue()
        assert "OVERFLOW" in pdf_text(data)
        assert "LAST INSTRUCTION" in pdf_text(data)
        with pytest.raises(ValueError, match="overflow"):
            Buildsheet(shed, layout=selected).generate(for_release=True)


def test_long_code_flags_overflow_without_using_unreadable_text():
    output = BytesIO()
    assert draw_vertical_code(Canvas(output), "X" * 300, (20, 20, 30, 100))


def test_release_archive_survives_changed_and_cleared_paint(shed):
    load = TruckLoad.objects.create(year=2026, load_number=99)
    shed.load = load
    shed.save()
    user = User.objects.create_user("paint-release", is_staff=True)
    release = release_load(load, user=user, order_date=date(2026, 12, 26))
    from inventory.services.order_release import _folder

    original = (_folder() / release.file_name).read_bytes()
    assert "Pure white" in pdf_text(original)
    shed.siding_custom_paint_code = "NEW CODE"
    shed.siding_custom_paint_name = "New paint"
    shed.save()
    assert "NEW CODE" in pdf_text(Buildsheet(shed).generate().getvalue())
    assert (_folder() / release.file_name).read_bytes() == original
    shed.siding_custom_paint_code = shed.siding_custom_paint_name = ""
    shed.save()
    assert "NEW CODE" not in pdf_text(Buildsheet(shed).generate().getvalue())
    assert (_folder() / release.file_name).read_bytes() == original


def test_native_without_notes_slot_cannot_release(shed):
    data = native_layout()
    data["elements"].pop()
    with pytest.raises(ValueError, match="Notes dynamic field"):
        Buildsheet(shed, layout=SimpleNamespace(layout_data=data)).generate(
            for_release=True
        )


def test_paint_changes_clear_construction_reviews_but_dates_do_not(shed):
    user = User.objects.create_user("paint-reviewer")
    shed.reviewed_by_1 = user
    shed.save()
    shed.pickup_date = date(2027, 1, 1)
    shed.save()
    shed.refresh_from_db()
    assert shed.reviewed_by_1 == user
    shed.trim_custom_paint_name = "Different cream"
    shed.save()
    shed.refresh_from_db()
    assert shed.reviewed_by_1 is None


def test_legacy_dynamic_notes_wrap_once_and_honor_whitespace_token(shed):
    layout = SimpleNamespace(
        layout_data={
            "notes_text": {
                "type": "text",
                "anchor": "bottom_left",
                "x": 90,
                "y": 130,
                "w": 700,
                "h": 400,
                "text": "{{\tnotes }}",
            }
        },
        background_image=None,
        background_pdf=None,
    )
    text = pdf_text(
        Buildsheet(shed, layout=layout).generate(for_release=True).getvalue()
    )
    assert text.count("Siding: Custom paint") == 1
    assert text.count("Keep manual instructions.") == 1


def test_pdf_background_preserves_complete_overflow_continuations(shed, tmp_path):
    background = BytesIO()
    page = Canvas(background, pagesize=(612, 792))
    page.drawString(40, 750, "PDF BACKGROUND")
    page.save()
    path = tmp_path / "background.pdf"
    path.write_bytes(background.getvalue())
    layout = SimpleNamespace(
        layout_data={},
        background_pdf=SimpleNamespace(path=str(path)),
        background_image=None,
    )
    shed.notes = "Long instruction " * 150 + "LAST INSTRUCTION"
    shed.save()
    data = Buildsheet(shed, layout=layout).generate().getvalue()
    pages = PdfReader(BytesIO(data)).pages
    assert len(pages) > 1
    assert "PDF BACKGROUND" in pages[0].extract_text()
    assert "OVERFLOW" in pages[0].extract_text()
    assert "LAST INSTRUCTION" in pdf_text(data)
    with pytest.raises(ValueError, match="overflow"):
        Buildsheet(shed, layout=layout).generate(for_release=True)


def test_real_edit_view_paint_labels_and_exact_save(shed, client):
    from bs4 import BeautifulSoup

    client.force_login(User.objects.create_user("paint-edit", is_staff=True))
    url = reverse("edit_shed", args=[shed.pk])
    response = client.get(url)
    assert response.status_code == 200
    soup = BeautifulSoup(response.content, "html.parser")
    assert soup.select_one("#shedEditForm") is not None
    # Deferred scripts execute in document order: hidden paint inputs must
    # be disabled before Designer takes its initial FormData snapshot.
    scripts = [tag["src"] for tag in soup.select("script[src]")]
    paint_script = next(
        i for i, src in enumerate(scripts) if "custom_paint_fields.js" in src
    )
    launch_script = next(
        i for i, src in enumerate(scripts) if "designer_launch.js" in src
    )
    assert paint_script < launch_script
    for part, label in (("siding", "Siding"), ("trim", "Trim")):
        for suffix in ("code", "name"):
            field_id = f"id_{part}_custom_paint_{suffix}"
            assert soup.find("label", attrs={"for": field_id}).get_text() == (
                f"{label} custom paint color {suffix}:"
            )
            assert soup.find(id=field_id)["type"] == "text"
    form = response.context["shed_form"]
    data = {
        name: (form[name].value() if form[name].value() is not None else "")
        for name in form.fields
    }
    data.update(
        {
            "siding_custom_paint_code": " ACME / 7005-A ",
            "siding_custom_paint_name": "Pure white, special mix",
            "trim_custom_paint_code": "TRIM #42",
            "trim_custom_paint_name": "Warm cream",
            "notes": "Keep manual instructions.\r\nHinge left.",
        }
    )
    formset = response.context["option_formset"]
    data.update(
        {
            f"{formset.prefix}-{name}": value
            for name, value in formset.management_form.initial.items()
        }
    )
    for name, field in form.fields.items():
        if (
            getattr(field.widget, "input_type", "") == "checkbox"
            and not form[name].value()
        ):
            data.pop(name, None)
    result = client.post(url, data)
    assert result.status_code == 302
    assert result.url == url
    shed.refresh_from_db()
    assert shed.siding_custom_paint_code == " ACME / 7005-A "
    assert shed.trim_custom_paint_code == "TRIM #42"
    assert shed.notes == "Keep manual instructions.\r\nHinge left."

    layout = BuildsheetLayout.objects.create(
        name="Edit view paint preview", layout_data=native_layout()
    )
    editor_url = reverse("buildsheet_layout_editor", args=[layout.pk])
    editor = client.get(editor_url)
    assert editor.status_code == 200
    preview_soup = BeautifulSoup(editor.content, "html.parser")
    preview_form = preview_soup.select_one("#native-preview")
    preview_url = reverse("native_buildsheet_preview", args=[layout.pk])
    assert preview_form["action"] == preview_url
    assert preview_form["method"] == "post"
    assert preview_form["target"] == "_blank"
    assert (
        preview_soup.find("label", attrs={"for": "preview-serial"}).get_text(strip=True)
        == "Shed serial (optional)"
    )
    assert (
        preview_form.select_one("button[type=submit]").get_text(strip=True)
        == "Preview PDF"
    )

    def preview_pdf():
        response = client.post(
            preview_url,
            {"serial": shed.serial, "layout_data": json.dumps(layout.layout_data)},
        )
        assert response.status_code == 200
        assert response["Content-Type"] == "application/pdf"
        return b"".join(response.streaming_content)

    pdf = preview_pdf()
    assert len(PdfReader(BytesIO(pdf)).pages) == 1
    text = pdf_text(pdf)
    assert text.count("Siding: Custom paint") == 1
    assert text.count("Trim: Custom paint") == 1
    assert "Pure white, special mix" in text
    assert "Keep manual instructions.\nHinge left." in text
    shed.notes = "Long instruction " * 150 + "END OF INSTRUCTIONS"
    shed.save()
    pdf = preview_pdf()
    assert len(PdfReader(BytesIO(pdf)).pages) > 1
    text = pdf_text(pdf)
    assert "OVERFLOW" in text
    assert "END OF INSTRUCTIONS" in text


@pytest.mark.parametrize("line_ending", ["\n", "\r\n", "\r"])
def test_notes_line_endings_render_without_glyphs_or_lost_text(line_ending):
    text = line_ending.join(["Manual note  #42!", "", "Keep the left hinge.", ""])
    assert wrapped_lines(text, "Helvetica", 10, 550) == [
        "Manual note  #42!",
        "",
        "Keep the left hinge.",
        "",
    ]

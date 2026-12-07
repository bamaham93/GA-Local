import json
from io import BytesIO

import pytest
from django.contrib.auth.models import User
from django.urls import reverse
from pypdf import PdfReader

from inventory.buildsheet_native import NATIVE_FORMAT, selected_marks, validate_native
from inventory.models import (
    BuildsheetLayout,
    Shed,
    ShedOption,
    ShedOptionAssignment,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def shed():
    return Shed.objects.create(
        serial="LSNATIVE001",
        width="10",
        length="16",
        style="M",
        siding_painted=True,
        siding_color="Whi",
        trim_color="Black",
        roofing_color="DBla",
        status="inv",
    )


@pytest.fixture
def brace():
    return ShedOption.objects.create(name="Extra Bracing", code="BRACE")


def element(kind, text, y, **kwargs):
    return {"type": kind, "x": 30, "y": y, "w": 280, "h": 26, "text": text} | kwargs


def document(brace):
    return {
        "format": NATIVE_FORMAT,
        "elements": [
            element("text", "Order {{serial}}", 25, font_size=20),
            element("box", "Notes", 60, style="outline"),
            element("box", "Floor", 100, style="filled"),
            element(
                "option",
                "Standard floor",
                140,
                rule={"default": True, "group": "floor"},
            ),
            element(
                "option",
                "Reinforced floor",
                175,
                rule={"option_ids": [brace.pk], "group": "floor"},
            ),
            element(
                "table",
                "Colors",
                225,
                h=90,
                rows=["White", "Black"],
                columns=["Siding", "Trim"],
                cells={
                    "0:0": {"field": "siding_color", "value": "Whi", "group": "siding"},
                    "1:0": {"default": True, "group": "siding"},
                    "1:1": {"field": "trim_color", "value": "Black", "mark": "circle"},
                },
            ),
        ],
    }


def pdf_pages(response):
    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    return PdfReader(BytesIO(b"".join(response.streaming_content))).pages


def test_shed_features_override_defaults_including_table_cells(shed, brace):
    elements = validate_native(document(brace))["elements"]
    assert selected_marks(elements, shed) == {(3, None), (5, "0:0"), (5, "1:1")}
    assert selected_marks(elements, None) == {(3, None), (5, "1:0")}

    ShedOptionAssignment.objects.create(shed=shed, option=brace)
    assert selected_marks(elements, shed) == {(4, None), (5, "0:0"), (5, "1:1")}


def test_native_editor_preview_publish_and_duplicate(client, shed, brace):
    client.force_login(User.objects.create_user("layout-author", is_staff=True))
    old_default = BuildsheetLayout.objects.create(
        name="Original overlay", is_default=True
    )
    response = client.post(
        reverse("buildsheet_layout_create"),
        {"name": "Native draft", "layout_format": NATIVE_FORMAT},
        follow=True,
    )
    assert response.status_code == 200
    assert b"Add Table" in response.content
    layout = BuildsheetLayout.objects.get(name="Native draft")
    old_default.refresh_from_db()
    assert old_default.is_default

    data = document(brace)
    pages = pdf_pages(
        client.post(
            reverse("native_buildsheet_preview", args=[layout.pk]),
            {"layout_data": json.dumps(data), "serial": shed.serial},
        )
    )
    page_text = pages[0].extract_text()
    for label in (
        "Order LSNATIVE001",
        "Notes",
        "Floor",
        "White",
        "Black",
        "Siding",
        "Trim",
    ):
        assert label in page_text
    assert "Shed Options List" in pages[1].extract_text()
    layout.refresh_from_db()
    assert layout.layout_data["elements"] == []

    response = client.post(
        reverse("buildsheet_layout_save", args=[layout.pk]),
        {"layout_data": data, "is_default": True},
        content_type="application/json",
    )
    assert response.status_code == 200, response.content
    layout.refresh_from_db()
    old_default.refresh_from_db()
    assert layout.is_default and not old_default.is_default
    assert layout.audit_logs.count() == 2
    pages = pdf_pages(client.get(reverse("filled_form", args=[shed.pk])))
    assert pages[0].extract_text() == page_text

    response = client.post(reverse("duplicate_native_buildsheet", args=[layout.pk]))
    assert response.status_code == 302
    duplicate = BuildsheetLayout.objects.get(name="Copy of Native draft")
    assert duplicate.layout_data == layout.layout_data
    assert not duplicate.is_default


def test_invalid_layout_and_nonstaff_access_are_rejected(client, brace):
    layout = BuildsheetLayout.objects.create(
        name="Native draft",
        layout_data={"format": NATIVE_FORMAT, "elements": []},
    )
    save = reverse("buildsheet_layout_save", args=[layout.pk])
    preview = reverse("native_buildsheet_preview", args=[layout.pk])
    data = document(brace)
    data["elements"][4]["rule"]["default"] = True
    client.force_login(User.objects.create_user("layout-author", is_staff=True))
    response = client.post(save, {"layout_data": data}, content_type="application/json")
    assert response.status_code == 400
    assert "more than one default" in response.json()["error"]

    data["elements"][4]["rule"]["default"] = False
    data["elements"][0]["x"] = 700
    assert client.post(preview, {"layout_data": json.dumps(data)}).status_code == 400

    client.force_login(User.objects.create_user("regular-user"))
    assert client.post(preview).status_code == 403
    assert client.post(save, {}, content_type="application/json").status_code == 403


def test_table_cells_keep_wireframe_and_fill_only_selected_blocks():
    from unittest.mock import Mock

    from inventory.buildsheet_native import _table

    pdf = Mock()
    table = {
        "text": "Colors",
        "rows": ["White"],
        "columns": ["Siding"],
        "cells": {"0:0": {"mark": "filled"}},
    }
    _table(pdf, table, 0, {(0, "0:0")}, (20, 200, 160, 90), {})

    rectangles = pdf.rect.call_args_list
    assert len(rectangles) == 5
    assert rectangles[-2].kwargs == {"fill": 1, "stroke": 1}
    assert rectangles[-1].kwargs == {"fill": 0, "stroke": 1}



def test_multiple_field_values_and_legacy_rules(shed, brace):
    data = document(brace)
    data["elements"][4]["rule"]["default"] = True
    client.force_login(User.objects.create_user("layout-author", is_staff=True))
    response = client.post(save, {"layout_data": data}, content_type="application/json")
    assert response.status_code == 400
    assert "more than one default" in response.json()["error"]

    data["elements"][4]["rule"]["default"] = False
    data["elements"][0]["x"] = 700
    assert client.post(preview, {"layout_data": json.dumps(data)}).status_code == 400

    client.force_login(User.objects.create_user("regular-user"))
    assert client.post(preview).status_code == 403
    assert client.post(save, {}, content_type="application/json").status_code == 403


def test_table_cells_keep_wireframe_and_fill_only_selected_blocks():
    from unittest.mock import Mock

    from inventory.buildsheet_native import _table

    pdf = Mock()
    table = {
        "text": "Colors",
        "rows": ["White"],
        "columns": ["Siding"],
        "cells": {"0:0": {"mark": "filled"}},
    }
    _table(pdf, table, 0, {(0, "0:0")}, (20, 200, 160, 90), {})

    rectangles = pdf.rect.call_args_list
    assert len(rectangles) == 5
    assert rectangles[-2].kwargs == {"fill": 1, "stroke": 1}
    assert rectangles[-1].kwargs == {"fill": 0, "stroke": 1}



def test_multiple_field_values_and_legacy_rules(shed, brace):
    data = document(brace)
    rule = data["elements"][4]["rule"]
    rule.update(field="siding_color", values=["Whi", "Black"], option_ids=[])
    elements = validate_native(data)["elements"]
    assert (4, None) in selected_marks(elements, shed)
    shed.siding_color = "Black"
    assert (4, None) in selected_marks(elements, shed)
    shed.siding_color = "Avocado"
    assert (4, None) not in selected_marks(elements, shed)
    rule["values"] = ["invalid"]
    with pytest.raises(ValueError):
        validate_native(data)

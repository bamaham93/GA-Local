"""A layout's dormer detail follows the shed's actual saved option."""

import json
from io import BytesIO

import pytest
from django.contrib.auth.models import User
from django.urls import reverse
from inventory.buildsheet_dormer import (
    ARTWORK,
    Linework,
    dormer_selections,
    draw_linework,
)
from inventory.buildsheet_native import validate_native
from inventory.buildsheet_tool import Buildsheet
from inventory.models import BuildsheetLayout, Shed, ShedOption, ShedOptionAssignment
from pypdf import PdfReader

pytestmark = [pytest.mark.django_db, pytest.mark.fast]

NATIVE = {"type": "dormer", "x": 30, "y": 40, "w": 180, "h": 100}
OVERLAY = {
    "type": "dormer",
    "anchor": "center",
    "x": 1239,
    "y": 1614,
    "w": 729,
    "h": 405,
}


@pytest.fixture
def shed():
    return Shed.objects.create(
        serial="DORMERTEST",
        width="10",
        length="16",
        style="M",
        status="toord",
        siding_color="Whi",
        trim_color="Whi",
        door_color="Whi",
        roofing_color="CGray",
    )


def assign(shed, *, code="", name="", mapping="", quantity=1):
    option = ShedOption.objects.create(
        name=name or f"Test {code}", code=code, designer_mapping=mapping
    )
    return ShedOptionAssignment.objects.create(
        shed=shed, option=option, quantity=quantity
    )


def save_layout(client, data):
    client.force_login(User.objects.create_user("dormer-editor", is_staff=True))
    initial = {"format": "native-v1", "elements": []} if "format" in data else {}
    layout = BuildsheetLayout.objects.create(name="Dormer detail", layout_data=initial)
    response = client.post(
        reverse("buildsheet_layout_save", args=[layout.pk]),
        json.dumps({"layout_data": data, "is_default": False}),
        content_type="application/json",
    )
    assert response.status_code == 200, response.content
    layout.refresh_from_db()
    return layout


def render(shed, layout):
    return PdfReader(Buildsheet(shed, layout=layout).generate()).pages[0]


@pytest.mark.parametrize(
    "code,kind,label",
    [
        ("SOTD", "transom", "Transom Dormer"),
        ("SOCD", "country", "Country Dormer"),
        ("SOFD", "frontier", "Frontier Dormer"),
        ("SOCDD", "country_doors", "Country Dormer with Doors"),
        ("SOD", "reverse_gable", "Reverse Gable Dormer"),
    ],
)
def test_uses_canonical_ebms_mapping(shed, code, kind, label):
    assign(shed, code=code)
    assert dormer_selections(shed) == [(kind, label, 1)]
    layout = BuildsheetLayout.objects.create(
        name="Test dormer", layout_data={"format": "native-v1", "elements": [NATIVE]}
    )
    page = render(shed, layout)
    assert label in page.extract_text()
    ops = page.get_contents().operations
    assert sum(operator == b"S" for _, operator in ops) == len(ARTWORK[kind].paths)
    assert not any(operator == b"Do" for _, operator in ops)  # vector paths, not images


def test_explicit_mapping_and_multiple_assignments(shed):
    assign(shed, name="Custom option", mapping="dormer_country", quantity=2)
    assign(shed, code="SOD")
    assert dormer_selections(shed) == [
        ("country", "Country Dormer", 2),
        ("reverse_gable", "Reverse Gable Dormer", 1),
    ]


def test_unknown_coded_dormer_is_not_guessed(shed):
    option = ShedOption.objects.get(name="Country Dormer")
    option.code = "OTHER"
    option.designer_mapping = ""
    option.save(update_fields=["code", "designer_mapping"])
    ShedOptionAssignment.objects.create(shed=shed, option=option)
    assert dormer_selections(shed) == [(None, "Review dormer: Country Dormer", 1)]


def test_native_dormer_element_round_trip_and_real_preview(client, shed):
    data = {"format": "native-v1", "elements": [NATIVE]}
    layout = save_layout(client, data)
    assert layout.layout_data == data
    response = client.get(reverse("buildsheet_layout_editor", args=[layout.pk]))
    assert b"Add Dormer Detail" in response.content
    assign(shed, code="SOFD")
    response = client.post(
        reverse("native_buildsheet_preview", args=[layout.pk]),
        {"layout_data": json.dumps(data), "serial": shed.serial},
    )
    assert response.status_code == 200, response.content
    page = PdfReader(BytesIO(b"".join(response.streaming_content))).pages[0]
    assert "Frontier Dormer" in page.extract_text()
    assert "Sample dormer detail" not in page.extract_text()
    assert b"30 652 180 100 re W* n" in page.get_contents().get_data()


def test_native_preview_is_sample_but_real_shed_without_dormer_is_blank(client, shed):
    data = {"format": "native-v1", "elements": [NATIVE]}
    layout = save_layout(client, data)
    response = client.post(
        reverse("native_buildsheet_preview", args=[layout.pk]),
        {"layout_data": json.dumps(data)},
    )
    assert response.status_code == 200, response.content
    page = PdfReader(BytesIO(b"".join(response.streaming_content))).pages[0]
    assert "Sample dormer detail" in page.extract_text()
    blank = render(shed, layout)
    assert "Dormer" not in blank.extract_text()
    assert not any(operator == b"S" for _, operator in blank.get_contents().operations)


def test_native_dormer_bounds_validated():
    with pytest.raises(ValueError):
        validate_native({"format": "native-v1", "elements": [{**NATIVE, "w": 700}]})


def test_overlay_dormer_saves_and_renders_selected_option(client, shed):
    layout = save_layout(client, {"Dormer Detail": OVERLAY})
    assert layout.layout_data["Dormer Detail"]["type"] == "dormer"
    assign(shed, code="SOCDD")
    page = render(shed, layout)
    assert "Country Dormer with Doors" in page.extract_text()
    assert sum(
        operator == b"S" for _, operator in page.get_contents().operations
    ) >= len(ARTWORK["country_doors"].paths)


def test_vector_artwork_keeps_its_aspect_ratio_and_stays_centered():
    from unittest.mock import Mock

    pdf = Mock()
    artwork = Linework(10, 5, paths=(((0, 0), (10, 5)),))
    draw_linework(pdf, (10, 20, 100, 100), artwork)
    pdf.beginPath.return_value.moveTo.assert_called_once_with(10, 45)
    pdf.beginPath.return_value.lineTo.assert_called_once_with(110, 95)
    pdf.drawPath.assert_called_once_with(pdf.beginPath.return_value, stroke=1, fill=0)


def test_multi_assignment_list_prints_every_label(client, shed):
    data = {"format": "native-v1", "elements": [NATIVE]}
    layout = save_layout(client, data)
    assign(shed, code="SOTD")
    assign(shed, code="SOFD", quantity=2)
    page = render(shed, layout)
    assert "Transom Dormer" in page.extract_text()
    assert "Frontier Dormer ×2" in page.extract_text()


def test_three_sketch_families_cover_all_five_types():
    transom = ARTWORK["transom"]
    country = ARTWORK["country"]
    gable = ARTWORK["reverse_gable"]
    assert len(transom.paths) == 8  # facade, two roof lines, five dividers
    assert len(country.paths) == 6  # facade, two roof lines, three windows
    assert len(gable.paths) == 2  # triangular front and cheek
    assert ARTWORK["frontier"] is country
    assert ARTWORK["country_doors"] is country
    for drawing in (transom, country, gable):
        assert all(
            0 <= x <= drawing.width and 0 <= y <= drawing.height
            for path in drawing.paths
            for x, y in path
        )

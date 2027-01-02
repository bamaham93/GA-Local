"""Shed-level grids remain independent of trim and per-option metadata."""

from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from bs4 import BeautifulSoup
from django.contrib.auth.models import User
from django.forms.models import model_to_dict
from django.urls import reverse
from inventory.buildsheet_native import selected_marks, validate_native
from inventory.buildsheet_text import render_dynamic_text
from inventory.buildsheet_tool import WINDOW_GRID_ELEMENTS, Buildsheet
from inventory.forms import ShedForm, ShedOptionFormSet
from inventory.models import BuildsheetLayout, Shed, ShedOption
from inventory.services.order_spec import build_order_spec, spec_fingerprint
from pypdf import PdfReader

pytestmark = [pytest.mark.django_db, pytest.mark.fast]


@pytest.fixture
def shed():
    return Shed.objects.create(
        serial="GRIDTEST",
        style="M",
        width="10",
        length="16",
        siding_color="Whi",
        trim_color="Whi",
        window_trim_color="Black",
        roofing_color="DBla",
        status="toord",
    )


def post_data(shed, **updates):
    data = model_to_dict(shed, fields=list(ShedForm(instance=shed).fields))
    data = {key: "" if val is None else val for key, val in data.items()}
    prefix = ShedOptionFormSet.get_default_prefix()
    data.update({f"{prefix}-TOTAL_FORMS": 0, f"{prefix}-INITIAL_FORMS": 0})
    data.update(updates)
    return data


def test_add_modal_and_bound_errors_show_only_selected_custom_fields(client, shed):
    client.force_login(User.objects.create_user("grid-modal", is_staff=True))
    url = reverse("wishlist")
    response = client.get(url)
    soup = BeautifulSoup(response.content, "html.parser")
    modal = soup.select_one("#addShedModal")
    assert modal
    values = {item["value"] for item in modal.select("#id_window_grid_color option")}
    assert values == {"", "Whi", "Brown", "Black"}
    assert modal.select_one("#id_window_trim_color")
    assert not modal.select("[name^=roofing_custom_paint_]")
    assert len(modal.select("[data-custom-paint-group][hidden]")) == 5

    response = client.post(
        url,
        post_data(
            shed,
            serial="",
            width="",  # force re-render
            siding_color="custom",
            siding_custom_paint_code="Stored form input",
            window_grid_color="Brown",
        ),
    )
    modal = BeautifulSoup(response.content, "html.parser").select_one("#addShedModal")
    assert not modal.select_one('[data-custom-paint-group="siding_color"]').has_attr(
        "hidden"
    )
    assert modal.select_one('[data-custom-paint-group="trim_color"]').has_attr("hidden")
    assert (
        modal.select_one("#id_siding_custom_paint_code")["value"] == "Stored form input"
    )
    assert (
        modal.select_one("#id_window_grid_color option[selected]")["value"] == "Brown"
    )


def test_save_independent_color_and_clear_stale_paint_without_touching_roof(
    client, shed
):
    client.force_login(User.objects.create_user("grid-edit", is_staff=True))
    shed.roofing_custom_paint_code = "historic"
    shed.roofing_custom_paint_name = "historic name"
    shed.save()
    old = spec_fingerprint(shed)
    url = reverse("edit_shed", args=[shed.pk])
    data = post_data(
        shed,
        window_grid_color="Brown",
        siding_color="custom",
        siding_custom_paint_code=" ACME #1 ",
        trim_custom_paint_code="ignore stale",
        roofing_custom_paint_code="ignore forged",
    )
    response = client.post(url, data)
    assert response.status_code == 302
    shed.refresh_from_db()
    assert shed.window_grid_color == "Brown"
    assert shed.window_trim_color == "Black"
    assert shed.siding_custom_paint_code == " ACME #1 "
    assert shed.trim_custom_paint_code == ""
    assert shed.roofing_custom_paint_code == "historic"
    assert shed.roofing_custom_paint_name == "historic name"
    assert spec_fingerprint(shed) != old
    assert "Window grid color: Brown" in build_order_spec(shed)[0].details

    data = post_data(shed, siding_color="Whi", siding_custom_paint_code="stale")
    assert client.post(url, data).status_code == 302
    shed.refresh_from_db()
    assert shed.siding_custom_paint_code == ""


def test_invalid_grid_choice_and_review_invalidation(shed):
    assert shed.window_grid_color == ""
    form = ShedForm(post_data(shed, window_grid_color="custom"), instance=shed)
    assert not form.is_valid()
    assert "window_grid_color" in form.errors
    shed.refresh_from_db()
    shed.reviewed_by_1 = User.objects.create_user("grid-reviewer")
    shed.save()
    shed.window_grid_color = "Whi"
    shed.save()
    shed.refresh_from_db()
    assert shed.reviewed_by_1 is None


def test_dynamic_text_preserves_existing_option_fallback(shed):
    assert render_dynamic_text("{{window_grid_color}}", shed) == ""
    option = ShedOption.objects.create(name="Window Box", code="WB")
    shed.option_links.create(option=option, window_grid_color="Whi")
    assert render_dynamic_text("{{window_grid_color}}", shed) == "White"
    shed.window_grid_color = "Brown"
    assert render_dynamic_text(
        "{{window_trim_color}} / {{window_grid_color}}", shed
    ) == ("Black / Brown")


def test_native_rules_and_legacy_pdf_choose_only_matching_grid(shed, client):
    client.force_login(User.objects.create_user("grid-layout", is_staff=True))
    native = validate_native(
        {
            "format": "native-v1",
            "elements": [
                {
                    "type": "option",
                    "x": 40,
                    "y": 40 + i * 30,
                    "w": 100,
                    "h": 25,
                    "text": label,
                    "rule": {"field": "window_grid_color", "value": value},
                }
                for i, (value, label) in enumerate(WINDOW_GRID_ELEMENTS.items())
            ],
        }
    )
    assert selected_marks(native["elements"], shed) == set()
    shed.window_grid_color = "Brown"
    shed.save()
    assert selected_marks(native["elements"], shed) == {
        (list(WINDOW_GRID_ELEMENTS).index("Brown"), None)
    }
    generated = Buildsheet(shed, layout=SimpleNamespace(layout_data=native)).generate()
    assert len(PdfReader(BytesIO(generated.getvalue())).pages) == 1

    legacy = BuildsheetLayout.objects.create(
        name="Grid alignment",
        layout_data={
            label: {
                "type": "circle",
                "x": 700,
                "y": 800 + i * 80,
                "w": 100,
                "h": 50,
                "shed_option_ids": [],
            }
            for i, label in enumerate(WINDOW_GRID_ELEMENTS.values())
        },
    )
    response = client.get(reverse("buildsheet_layout_editor", args=[legacy.pk]))
    for label in WINDOW_GRID_ELEMENTS.values():
        assert f'value="{label}"' in response.content.decode()
    buildsheet = Buildsheet(shed, layout=legacy)
    assert not buildsheet._uses_direct_option_selection
    with patch.object(
        buildsheet, "circle_option", wraps=buildsheet.circle_option
    ) as mark:
        generated = buildsheet.generate()
    assert len(PdfReader(BytesIO(generated.getvalue())).pages) == 1
    assert [
        args[1]
        for args, _ in mark.call_args_list
        if args[1] in WINDOW_GRID_ELEMENTS.values()
    ] == [WINDOW_GRID_ELEMENTS["Brown"]]

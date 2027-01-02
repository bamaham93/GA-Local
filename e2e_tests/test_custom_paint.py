"""Use the shed editor and its real buildsheet preview; synthetic paint only."""

from io import BytesIO

import pytest
from playwright.sync_api import expect
from pypdf import PdfReader

from .designer_helpers import designer_session_cookie
from .test_designer_import import in_database

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def test_custom_paint_editor_preview_and_overflow(page, live_server, tmp_path):
    from inventory.models import BuildsheetLayout, Shed

    session = designer_session_cookie("custom-paint-editor", staff=True)

    def setup():
        shed = Shed.objects.create(
            serial="PAINT-E2E",
            width="10",
            length="16",
            style="AFram",
            status="toord",
            siding_color="Whi",
            trim_color="Whi",
            roofing_color="CGray",
            notes="Manual note\nKeep the left hinge.",
        )
        layout = BuildsheetLayout.objects.create(
            name="Paint example",
            layout_data={
                "format": "native-v1",
                "elements": [
                    {
                        "type": "table",
                        "x": 30,
                        "y": 100,
                        "w": 400,
                        "h": 280,
                        "text": "Colors",
                        "rows": ["White", "Black"],
                        "columns": ["Siding", "Trim"],
                        "cells": {},
                    },
                    {
                        "type": "text",
                        "x": 30,
                        "y": 500,
                        "w": 550,
                        "h": 220,
                        "text": "{{notes}}",
                        "font_size": 10,
                    },
                ],
            },
        )
        return shed.pk, layout.pk

    shed_id, layout_id = in_database(setup)
    page.context.add_cookies(
        [{"name": "sessionid", "value": session, "url": live_server.url}]
    )
    from django.urls import reverse

    page.goto(live_server.url + reverse("edit_shed", args=[shed_id]))
    expect(page.locator("#shedEditForm")).to_be_visible()
    page.locator("#id_siding_color").select_option("custom")
    page.get_by_label("Siding custom paint color code:", exact=True).fill(
        " ACME / 7005-A "
    )
    page.get_by_label("Siding custom paint color name:", exact=True).fill(
        "Pure white, special mix"
    )
    page.locator("#id_trim_color").select_option("custom")
    page.get_by_label("Trim custom paint color code:", exact=True).fill("TRIM #42")
    page.get_by_label("Trim custom paint color name:", exact=True).fill("Warm cream")
    page.get_by_role("button", name="Save", exact=True).click()
    expect(
        page.get_by_label("Siding custom paint color code:", exact=True)
    ).to_have_value(" ACME / 7005-A ")
    assert in_database(
        lambda: Shed.objects.values_list(
            "siding_custom_paint_code",
            "siding_custom_paint_name",
            "trim_custom_paint_code",
            "trim_custom_paint_name",
        ).get(pk=shed_id)
    ) == (" ACME / 7005-A ", "Pure white, special mix", "TRIM #42", "Warm cream")
    assert (
        in_database(lambda: Shed.objects.get(pk=shed_id).notes).replace("\r\n", "\n")
        == "Manual note\nKeep the left hinge."
    )
    page.screenshot(path=str(tmp_path / "paint-editor.png"), full_page=True)

    page.goto(live_server.url + reverse("buildsheet_layout_editor", args=[layout_id]))
    preview_url = live_server.url + reverse(
        "native_buildsheet_preview", args=[layout_id]
    )
    preview_bytes = []

    def capture_preview(route):
        # PDF popup/download navigation can discard the CDP response body. Capture
        # the exact browser POST's server response, then deliver it unchanged.
        assert route.request.method == "POST"
        response = route.fetch()
        assert response.status == 200
        preview_bytes.append(response.body())
        route.fulfill(response=response)

    page.context.route(preview_url, capture_preview)
    page.get_by_label("Shed serial (optional)").fill("PAINT-E2E")
    with page.context.expect_event(
        "response", predicate=lambda r: r.url == preview_url
    ) as response:
        page.get_by_role("button", name="Preview PDF", exact=True).click()
    pdf = preview_bytes.pop()
    assert response.value.status == 200
    (tmp_path / "paint-preview.pdf").write_bytes(pdf)
    reader = PdfReader(BytesIO(pdf))
    assert len(reader.pages) == 1
    text = reader.pages[0].extract_text()
    assert text.count("Siding: Custom paint") == 1
    assert text.count("Trim: Custom paint") == 1
    assert "Pure white, special mix" in text
    assert "TRIM #42" in text
    assert "Warm cream" in text
    assert "Manual note" in text

    def too_long():
        shed = Shed.objects.get(pk=shed_id)
        shed.notes = "Long instruction " * 150 + "END OF INSTRUCTIONS"
        shed.save()

    in_database(too_long)
    with page.context.expect_event(
        "response", predicate=lambda r: r.url == preview_url
    ) as response:
        page.get_by_role("button", name="Preview PDF", exact=True).click()
    pdf = preview_bytes.pop()
    (tmp_path / "paint-overflow.pdf").write_bytes(pdf)
    pages = PdfReader(BytesIO(pdf)).pages
    assert len(pages) > 1
    text = "\n".join(p.extract_text() for p in pages)
    assert "OVERFLOW" in text
    assert "END OF INSTRUCTIONS" in text


def test_add_shed_modal_custom_paint_visibility(page, live_server):
    from django.urls import reverse

    session = designer_session_cookie("custom-paint-add", staff=True)
    page.context.add_cookies(
        [{"name": "sessionid", "value": session, "url": live_server.url}]
    )
    page.goto(live_server.url + reverse("wishlist"))
    page.locator('[data-bs-target="#addShedModal"]').first.click()
    modal = page.locator("#addShedModal")
    expect(modal).to_be_visible()
    expect(modal.locator("#id_window_grid_color")).to_be_visible()
    expect(modal.locator("#id_roofing_custom_paint_code")).to_have_count(0)
    for part in ("siding", "trim", "window_trim", "shutter", "door"):
        color = modal.locator(f"#id_{part}_color")
        code = modal.locator(f"#id_{part}_custom_paint_code")
        name = modal.locator(f"#id_{part}_custom_paint_name")
        expect(code).to_be_hidden()
        expect(code).to_be_disabled()
        color.select_option("custom")
        expect(code).to_be_visible()
        expect(name).to_be_visible()
        code.fill("Example")
        color.select_option("Whi")
        expect(code).to_be_hidden()
        expect(code).to_be_disabled()
        color.select_option("custom")
        expect(code).to_have_value("Example")
        color.select_option("Whi")
    modal.locator("#id_window_grid_color").select_option("Brown")
    expect(modal.locator("#id_window_trim_color")).to_have_value("Whi")


def test_overlay_grid_color_circle_can_be_placed_and_saved(page, live_server):
    from .test_buildsheet_logo import open_editor

    saved = open_editor(page, live_server, {})
    page.select_option("#new-elem-type", "Window Grid: Brown")
    expect(page.locator("#new-elem-options")).to_be_hidden()
    page.fill("#new-elem-x", "1200")
    page.click("#btn-add-element")
    marker = page.locator('.layout-element[data-name="Window Grid: Brown"]')
    expect(marker).to_be_visible()
    expect(page.locator("#props-type")).to_be_disabled()
    page.click("#btn-save")
    page.click("#btn-confirm-save")
    expect(page.locator("#save-status")).to_contain_text("saved")
    assert saved()["Window Grid: Brown"]["type"] == "circle"

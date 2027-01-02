"""The dormer placeholder is draggable/resizable and persisted by both editors."""

import pytest
from playwright.sync_api import expect

from .test_buildsheet_logo import drag, open_editor

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def test_generated_layout_dormer(page, live_server):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    saved = open_editor(page, live_server, {"format": "native-v1", "elements": []})
    page.get_by_role("button", name="Add Dormer Detail").click()
    marker = page.locator('.buildsheet-element[data-type="dormer"]')
    expect(marker).to_be_visible()
    drag(page, marker, 80, 60)
    page.get_by_label("Width (pt)").fill("240")
    page.get_by_label("Width (pt)").press("Tab")
    page.get_by_role("button", name="Save Layout").click()
    expect(page.locator("#layout-status")).to_have_text("Layout saved.")
    [detail] = saved()["elements"]
    assert detail["type"] == "dormer" and detail["w"] == 240
    assert detail["x"] > 24 and detail["y"] > 24
    page.reload()
    expect(page.locator('.buildsheet-element[data-type="dormer"]')).to_be_visible()
    assert not errors


def test_overlay_layout_dormer(page, live_server):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    saved = open_editor(page, live_server, {})
    page.select_option("#new-elem-type", "dormer")
    expect(page.locator("#new-elem-options")).to_be_hidden()
    page.fill("#new-elem-x", "1200")
    page.click("#btn-add-element")
    marker = page.locator('.layout-element[data-name="Dormer Detail"]')
    expect(marker).to_be_visible()
    drag(page, marker, 40, 30)
    page.click("#btn-save")
    page.click("#btn-confirm-save")
    expect(page.locator("#save-status")).to_contain_text("saved")
    detail = saved()["Dormer Detail"]
    assert detail["type"] == "dormer" and (detail["w"], detail["h"]) == (729, 405)
    assert detail["x"] > 1200 and detail["y"] < 1500
    assert not errors

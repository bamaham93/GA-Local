"""Adding the company logo in both buildsheet layout editors."""

import pytest
from playwright.sync_api import expect

from .designer_helpers import designer_session_cookie
from .test_designer_import import in_database

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def open_editor(page, live_server, data):
    from inventory.models import BuildsheetLayout

    session = designer_session_cookie("layout-editor", staff=True)
    pk = in_database(
        lambda: BuildsheetLayout.objects.create(name="Logo", layout_data=data).pk
    )
    page.context.add_cookies(
        [{"name": "sessionid", "value": session, "url": live_server.url}]
    )
    page.goto(f"{live_server.url}/inventory/buildsheet/layouts/{pk}/editor/")
    return lambda: in_database(lambda: BuildsheetLayout.objects.get(pk=pk).layout_data)


def drag(page, locator, dx, dy):
    locator.scroll_into_view_if_needed()
    box = locator.bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + dx, y + dy, steps=10)
    page.mouse.up()


def test_generated_layout_logo(page, live_server):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    saved = open_editor(page, live_server, {"format": "native-v1", "elements": []})
    page.get_by_role("button", name="Add Logo").click()
    image = page.get_by_role("img", name="Green Acres Outdoor Living logo")
    expect(image).to_be_visible()
    assert image.evaluate("img => img.decode().then(() => img.naturalWidth)") == 696
    drag(page, page.locator('.buildsheet-element[data-type="logo"]'), 80, 60)
    page.get_by_label("Width (pt)").fill("240")
    page.get_by_label("Width (pt)").press("Tab")
    page.get_by_role("button", name="Save Layout").click()
    expect(page.locator("#layout-status")).to_have_text("Layout saved.")
    [logo] = saved()["elements"]
    assert logo["type"] == "logo" and logo["w"] == 240
    assert logo["x"] > 24 and logo["y"] > 24
    assert not errors


def test_overlay_layout_logo(page, live_server):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    saved = open_editor(page, live_server, {})
    page.select_option("#new-elem-type", "logo")
    expect(page.locator("#new-elem-options")).to_be_hidden()
    page.fill("#new-elem-x", "1200")
    page.click("#btn-add-element")
    marker = page.locator('.layout-element[data-name="Green Acres Logo"]')
    assert "logo" in marker.evaluate("el => getComputedStyle(el).backgroundImage")
    drag(page, marker, 40, 30)
    page.click("#btn-save")
    page.click("#btn-confirm-save")
    expect(page.locator("#save-status")).to_contain_text("saved")
    logo = saved()["Green Acres Logo"]
    assert logo["type"] == "logo" and (logo["w"], logo["h"]) == (729, 250)
    assert logo["x"] > 1200 and logo["y"] < 1500
    assert not errors

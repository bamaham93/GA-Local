"""Drag and resize in the overlay buildsheet layout editor."""

import pytest
from playwright.sync_api import expect

from .designer_helpers import designer_session_cookie
from .test_designer_import import in_database

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]

START = {"type": "box", "anchor": "center", "x": 1200, "y": 1600, "w": 600, "h": 300}


def test_drag_and_resize_are_saved(page, live_server):
    from inventory.models import BuildsheetLayout

    session = designer_session_cookie("layout-editor", staff=True)

    def create():
        return BuildsheetLayout.objects.create(
            name="Drag", layout_data={"spot": START}
        ).pk

    pk = in_database(create)
    page.context.add_cookies(
        [{"name": "sessionid", "value": session, "url": live_server.url}]
    )
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(f"{live_server.url}/inventory/buildsheet/layouts/{pk}/editor/")

    def drag(locator, dx, dy):
        locator.scroll_into_view_if_needed()
        box = locator.bounding_box()
        x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x + dx, y + dy, steps=10)
        page.mouse.up()

    marker = page.locator('.layout-element[data-name="spot"]')
    drag(marker, 60, 40)
    drag(marker.locator(".resize-handle"), 50, 30)
    page.click("#btn-save")
    page.click("#btn-confirm-save")
    expect(page.locator("#save-status")).to_contain_text("saved")

    def read():
        return BuildsheetLayout.objects.get(pk=pk).layout_data["spot"]

    saved = in_database(read)
    assert not errors
    assert saved["x"] > START["x"] and saved["y"] < START["y"]
    assert saved["w"] > START["w"] and saved["h"] > START["h"]

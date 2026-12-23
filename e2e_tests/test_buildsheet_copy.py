"""Copying a layout from an editor that has unsaved changes."""

import pytest
from playwright.sync_api import expect

from .designer_helpers import designer_session_cookie
from .test_designer_import import in_database

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]

NATIVE = {
    "format": "native-v1",
    "elements": [
        {
            "type": "box",
            "x": 40,
            "y": 40,
            "w": 200,
            "h": 40,
            "text": "Notes",
            "font_size": 12,
            "style": "outline",
        }
    ],
}
OVERLAY = {"spot": {"type": "text", "x": 1200, "y": 1600, "w": 600, "h": 100}}


@pytest.mark.parametrize("data", [NATIVE, OVERLAY], ids=["native", "overlay"])
@pytest.mark.parametrize(
    "choice,copied_edit", [("Save and copy", True), ("saved", False)]
)
def test_copy_with_unsaved_changes(page, live_server, data, choice, copied_edit):
    from inventory.models import BuildsheetLayout

    session = designer_session_cookie("layout-copier", staff=True)
    pk = in_database(
        lambda: BuildsheetLayout.objects.create(name="Test 2026", layout_data=data).pk
    )
    page.context.add_cookies(
        [{"name": "sessionid", "value": session, "url": live_server.url}]
    )
    page.goto(f"{live_server.url}/inventory/buildsheet/layouts/{pk}/editor/")

    if data is NATIVE:
        page.get_by_role("button", name="Bold", exact=True).click()
    else:
        page.locator(".layout-element").click()
        page.get_by_role("button", name="Italic", exact=True).click()
        page.click("#btn-apply-props")
    page.get_by_role("link", name="Make a Copy").click()
    label = "Copy saved version" if choice == "saved" else choice
    page.get_by_role("button", name=label).click()
    page.get_by_label("Name of the copy").fill("Test 2027")
    page.get_by_role("button", name="Make a Copy").click()
    expect(page.get_by_role("heading", name="Test 2027", exact=True)).to_be_visible()

    copy = in_database(
        lambda: BuildsheetLayout.objects.get(name="Test 2027").layout_data
    )
    element = copy["elements"][0] if data is NATIVE else copy["spot"]
    key = "bold" if data is NATIVE else "italic"
    assert element.get(key, False) is copied_edit

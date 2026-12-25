"""Changing line widths for a whole buildsheet from the editor."""

import pytest
from playwright.sync_api import expect

from .designer_helpers import designer_session_cookie
from .test_designer_import import in_database

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def option(y, **extra):
    return {
        "type": "option",
        "x": 40,
        "y": y,
        "w": 90,
        "h": 30,
        "text": "A-Frame",
        "font_size": 12,
        "rule": {
            "mark": "circle",
            "option_ids": [],
            "field": "",
            "value": "",
            "values": [],
            "default": True,
            "group": "",
        },
        **extra,
    }


def test_line_defaults(page, live_server):
    from inventory.models import BuildsheetLayout

    data = {
        "format": "native-v1",
        "elements": [option(40), option(90, stroke_width_pt=5)],
    }
    session = designer_session_cookie("layout-editor", staff=True)
    pk = in_database(
        lambda: BuildsheetLayout.objects.create(name="Test", layout_data=data).pk
    )
    page.context.add_cookies(
        [{"name": "sessionid", "value": session, "url": live_server.url}]
    )
    page.goto(f"{live_server.url}/inventory/buildsheet/layouts/{pk}/editor/")

    def drawn():
        """Widths in points. The browser rounds a drawn border to whole pixels."""
        return page.locator(".buildsheet-option-default").evaluate_all(
            """marks => marks.map(mark => Math.round(612 / 100 * parseFloat(
              mark.parentElement.style.getPropertyValue('--stroke').split(',')[1])))"""
        )

    dialog = page.get_by_role("dialog", name="Line defaults for this sheet")
    marks = dialog.get_by_label("Option circles and squares (pt)")
    assert drawn() == [2, 5]
    page.get_by_role("button", name="Line defaults").click()
    expect(marks).to_have_attribute("placeholder", "Standard (2)")
    expect(dialog).to_contain_text("1 element has its own line width")
    marks.fill("4")
    dialog.get_by_role("button", name="Cancel").click()
    assert drawn() == [2, 5]

    page.get_by_role("button", name="Line defaults").click()
    expect(marks).to_have_value("")
    marks.fill("4")
    dialog.get_by_role("button", name="Apply").click()
    expect(dialog).to_be_hidden()
    assert drawn() == [4, 5]
    page.get_by_role("button", name="Line defaults").click()
    dialog.get_by_label("Use these defaults there too").check()
    dialog.get_by_role("button", name="Apply").click()
    assert drawn() == [4, 4]
    page.get_by_role("button", name="Save Layout").click()
    expect(page.locator("#layout-status")).to_have_text("Layout saved.")
    page.reload()
    assert drawn() == [4, 4]
    saved = in_database(lambda: BuildsheetLayout.objects.get(pk=pk).layout_data)
    assert saved["defaults"] == {"mark_width_pt": 4}
    assert "stroke_width_pt" not in saved["elements"][1]

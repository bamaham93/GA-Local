"""Exercise precise editing through the Designer staff entry point."""

import base64
import json
from pathlib import Path

import pytest
from playwright.sync_api import expect

from .designer_helpers import designer_session_cookie


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    "fixture_name", ["designer_ls254169.json", "designer_quaker_10x10.json"]
)
def test_precise_tight_layout_survives_reopen(page, live_server, fixture_name):
    page.context.add_cookies(
        [
            {
                "name": "sessionid",
                "value": designer_session_cookie("opening-staff", staff=True),
                "url": live_server.url,
            }
        ]
    )
    fixture = json.loads(
        (Path(__file__).parents[1] / "tests" / "fixtures" / fixture_name).read_text()
    )
    config = fixture["configuration"]
    # Start with only the door, then add the listed trimmed windows through the UI.
    config["walls"]["front"] = [config["walls"]["front"][0]]
    encoded = base64.b64encode(json.dumps(config).encode()).decode()
    page.goto(live_server.url + "/designer/#d=" + encoded)
    page.get_by_role("button", name="Start Designing").click()
    page.get_by_role("button", name="Doors & Windows").click()
    page.locator('[data-add="win18x27"]').click()
    expect(page.locator(".op-row")).to_have_count(1)
    page.once("dialog", lambda dialog: dialog.dismiss())
    page.locator("[data-tight-fit]").click()
    expect(page.locator("[data-tight-fit]")).not_to_be_checked()
    page.once("dialog", lambda dialog: dialog.accept())
    page.locator("[data-tight-fit]").check()
    page.locator('[data-add="win18x27"]').click()
    page.locator('[data-add="win18x27"]').click()
    expect(page.locator(".op-row")).to_have_count(3)
    expect(
        page.locator('.window-options [data-val="trim"][aria-checked="true"]')
    ).to_have_count(2)
    expect(
        page.get_by_text("Tight fit: nominal openings only.", exact=False)
    ).to_be_visible()
    # Test coordinates are assumptions, not measurements from the listing photo.
    for index, inches in [(1, "42"), (2, "-42")]:
        field = page.locator(f'[data-opening-offset="{index}"]')
        field.fill(inches)
        field.press("Tab")
    # A sub-grid offset remains exact and visible through URL save/reopen.
    offset = page.locator('[data-opening-offset="1"]')
    offset.fill("40.125")
    offset.press("Tab")
    expect(offset).to_have_value("40.125")
    # Save locally via the actual Save Design control; do not submit the email form.
    page.locator("#saveBtn").click()
    page.locator("#dialog [data-close]").click()
    assert page.evaluate(
        "JSON.parse(localStorage.getItem('shed.saved'))[0].state.tightFitWalls"
    ) == ["front"]
    page.locator('[data-remove="1"]').click()
    expect(page.locator(".op-row")).to_have_count(2)
    page.locator('.nav-item[data-action="saved"]').click()
    page.locator('#dlgBody [data-load="0"]').click()
    expect(page.locator(".op-row")).to_have_count(3)
    expect(offset).to_have_value("40.125")
    saved_url = page.url
    page.reload()
    page.get_by_role("button", name="Start Designing").click()
    page.get_by_role("button", name="Doors & Windows").click()
    expect(page.locator(".op-row")).to_have_count(3)
    expect(page.locator('[data-opening-offset="1"]')).to_have_value("40.125")
    expect(page.locator("[data-tight-fit]")).to_be_checked()
    assert page.url == saved_url
    # Nominal overlap is rejected even with tight fit enabled.
    offset = page.locator('[data-opening-offset="1"]')
    offset.fill("30")
    offset.press("Tab")
    expect(offset).to_have_value("40.125")
    offset.fill("60")
    offset.press("Tab")
    expect(offset).to_have_value("40.125")
    page.get_by_role("button", name="Size", exact=True).click()
    page.locator("[data-wall-settings]").click()
    page.locator('[data-opening-rule="gap"]').fill("2")
    page.locator("[data-ws-save]").click()
    assert (
        page.evaluate(
            "JSON.parse(localStorage.getItem('shed.settings.v1')).openingRules.gap"
        )
        == 2
    )

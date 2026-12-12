import json
from pathlib import Path

import pytest
from playwright.sync_api import expect

from .designer_helpers import designer_session_cookie


def login_staff(page, live_server):
    page.context.add_cookies(
        [
            {
                "name": "sessionid",
                "value": designer_session_cookie("palette-staff", staff=True),
                "url": live_server.url,
            }
        ]
    )


def open_manager(page):
    page.get_by_role("button", name="Colors", exact=True).click()
    page.locator("[data-manage-colors]").click()


def set_preview(row, value):
    row.locator(".cm-hex").evaluate(
        "(input, value) => { input.value = value; input.dispatchEvent(new Event('input', {bubbles:true})); }",
        value,
    )


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
def test_model_colors_reorder_and_preview_values_persist(page, live_server):
    login_staff(page, live_server)
    page.goto(live_server.url + "/designer/")
    page.get_by_role("button", name="Start Designing").click()
    open_manager(page)
    rows = page.locator("#dlgBody .cm-row")
    count = rows.count()
    assert count > 25
    expect(rows.first.locator(".cm-name")).to_have_attribute("readonly", "")
    expect(page.locator("[data-cm-add], [data-cm-reset], [data-cm-del]")).to_have_count(
        0
    )
    moved_id = rows.nth(1).get_attribute("data-cm-id")
    moved_name = rows.nth(1).locator(".cm-name").input_value()
    set_preview(rows.nth(1), "#123456")
    rows.nth(1).locator(".cm-drag").drag_to(rows.first)
    expect(rows.first).to_have_attribute("data-cm-id", moved_id)
    expect(rows.first.locator(".cm-hex")).to_have_value("#123456")
    rows.first.locator(".cm-drag").press("ArrowDown")
    rows.nth(1).locator(".cm-drag").press("ArrowUp")
    with page.expect_download() as download:
        page.locator("[data-cm-export]").click()
    backup = json.loads(Path(download.value.path()).read_text())
    assert backup["colors"][0]["id"] == moved_id
    assert backup["colors"][0]["hex"] == "#123456"
    page.locator("[data-cm-save]").click()
    expect(page.locator("#dlgBody")).not_to_be_visible()
    page.reload()
    page.get_by_role("button", name="Start Designing").click()
    page.get_by_role("button", name="Colors", exact=True).click()
    for part in ("siding", "trim"):
        expect(page.locator(f'[data-color="{part}"]').first).to_have_attribute(
            "data-val", moved_id
        )
        expect(page.locator(f'[data-color="{part}"]').first).to_have_attribute(
            "title", moved_name
        )
    for _ in range(3):
        page.locator("[data-manage-colors]").click()
        expect(rows).to_have_count(count)
        expect(rows.first.locator(".cm-hex")).to_have_value("#123456")
        page.keyboard.press("Escape")


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
def test_previous_browser_colors_are_recovered_without_retyping_or_overwriting(
    page, live_server
):
    login_staff(page, live_server)
    previous = [
        {
            "name": name,
            "hex": value,
            "use": {
                "siding": "all",
                "trim": "all",
                "roof": "off",
                "door": "all",
                "shutter": "all",
            },
        }
        for name, value in [
            ("White", "#123456"),
            ("Clay", "#abcdef"),
            ("Old custom shade", "#987654"),
        ]
    ]
    page.add_init_script(
        'localStorage.setItem("shed.colors.v1", '
        + json.dumps(json.dumps(previous))
        + ");"
    )
    page.goto(live_server.url + "/designer/")
    page.wait_for_function(
        'localStorage.getItem("shed.colors.recovered.v2") === localStorage.getItem("shed.colors.v1")'
    )
    data = page.context.request.get(live_server.url + "/designer/colors/").json()
    assert next(c for c in data["colors"] if c["id"] == "paint:Whi")["hex"] == "#123456"
    assert previous[-1] in [
        {k: c[k] for k in ("name", "hex", "use")} for c in data["legacy_colors"]
    ]
    page.get_by_role("button", name="Start Designing").click()
    open_manager(page)
    row = page.locator('[data-cm-id="paint:Whi"]')
    set_preview(row, "#fefefe")
    page.locator("[data-cm-save]").click()
    expect(page.locator("#dlgBody")).not_to_be_visible()
    page.locator("[data-manage-colors]").click()
    page.locator("[data-cm-browser]").click()
    expect(page.locator('[data-cm-id="paint:Whi"] .cm-hex')).to_have_value("#fefefe")
    assert (
        page.evaluate('JSON.parse(localStorage.getItem("shed.colors.v1"))') == previous
    )


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
def test_color_categories_persist_and_custom_swatch_updates_design(page, live_server):
    login_staff(page, live_server)
    page.goto(live_server.url + "/designer/")
    page.get_by_role("button", name="Start Designing").click()
    open_manager(page)
    expect(page.locator('[data-cm-id="paint:Khaki"] select[data-category="siding_materials"]')).to_have_value("vinyl")
    expect(page.locator('[data-cm-id="paint:Clay"] select[data-category="siding_materials"]')).to_have_value("vinyl,paint")
    expect(page.locator('[data-cm-id="roof:DBla"] select[data-category="roof_types"]')).to_have_value("shingles")
    expect(page.locator('[data-cm-id="roof:dwood"] select[data-category="roof_types"]')).to_have_value("metal")
    page.locator('[data-cm-id="paint:Khaki"] select[data-category="siding_materials"]').select_option("vinyl,paint")
    page.locator("[data-cm-save]").click()
    expect(page.locator("#dlgBody")).not_to_be_visible()
    saved = page.context.request.get(live_server.url + "/designer/colors/").json()
    assert next(c for c in saved["colors"] if c["id"] == "paint:Khaki")["siding_materials"] == ["vinyl", "paint"]
    page.locator('[data-custom-color="siding"]').fill("#123456")
    design = page.evaluate(
        "JSON.parse(decodeURIComponent(escape(atob(location.hash.match(/#d=(.+)$/)[1]))))"
    )
    assert design["colors"]["siding"] == "#123456"

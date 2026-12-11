import pytest
from playwright.sync_api import expect


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
def test_color_manager_does_not_accumulate_dialog_listeners(page, live_server):
    page.goto(live_server.url + "/designer/")
    page.get_by_role("button", name="Start Designing").click()
    page.get_by_role("button", name="Colors", exact=True).click()
    manage = page.locator("[data-manage-colors]")
    manage.click()
    rows = page.locator("#dlgBody .cm-row")
    initial = rows.count()
    assert initial > 0
    original_names = rows.locator(".cm-name").evaluate_all(
        "(inputs) => inputs.map(input => input.value)"
    )
    page.keyboard.press("Escape")

    for _ in range(3):
        manage.click()
        expect(rows).to_have_count(initial)
        page.locator("[data-cm-add]").click()
        expect(rows).to_have_count(initial + 1)
        rows.last.locator(".cm-name").fill("Keep this color")
        page.locator("[data-cm-add]").click()
        expect(rows).to_have_count(initial + 2)
        rows.last.locator(".cm-name").fill("Remove this color")
        rows.last.locator("[data-cm-del]").click()
        expect(rows).to_have_count(initial + 1)
        expect(rows.last.locator(".cm-name")).to_have_value("Keep this color")
        assert rows.locator(".cm-name").evaluate_all(
            "(inputs) => inputs.map(input => input.value)"
        ) == original_names + ["Keep this color"]
        page.keyboard.press("Escape")

    manage.click()
    page.locator("[data-cm-add]").click()
    rows.last.locator(".cm-name").fill("Persist this color")
    page.locator("[data-cm-save]").click()
    manage.click()
    expect(rows).to_have_count(initial + 1)
    expect(rows.last.locator(".cm-name")).to_have_value("Persist this color")

import pytest
from playwright.sync_api import expect


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
def test_color_manager_does_not_accumulate_dialog_listeners(
    page, live_server, django_user_model
):
    _login_staff(page, live_server, django_user_model)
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


def _login_staff(page, live_server, django_user_model):
    from django.test import Client

    user = django_user_model.objects.create_user(
        username="color-manager", is_staff=True
    )
    client = Client()
    client.force_login(user)
    page.context.add_cookies(
        [
            {
                "name": "sessionid",
                "value": client.cookies["sessionid"].value,
                "url": live_server.url,
            }
        ]
    )


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
def test_dragged_order_is_shared_by_siding_and_trim(
    page, live_server, django_user_model
):
    _login_staff(page, live_server, django_user_model)
    page.goto(live_server.url + "/designer/")
    page.get_by_role("button", name="Start Designing").click()
    page.get_by_role("button", name="Colors", exact=True).click()
    page.locator("[data-manage-colors]").click()
    rows = page.locator("#dlgBody .cm-row")
    name = rows.nth(6).locator(".cm-name").input_value()
    rows.nth(6).locator(".cm-drag").drag_to(rows.first)
    expect(rows.first.locator(".cm-name")).to_have_value(name)
    # Editing a name before a second reorder must preserve the edit.
    rows.first.locator(".cm-name").fill("Shared first color")
    rows.first.locator(".cm-drag").press("ArrowDown")
    expect(rows.nth(1).locator(".cm-name")).to_have_value("Shared first color")
    rows.nth(1).locator(".cm-drag").press("ArrowUp")
    page.locator("[data-cm-save]").click()
    expect(page.locator("#dlgBody")).not_to_be_visible()
    page.reload()
    page.get_by_role("button", name="Start Designing").click()
    page.get_by_role("button", name="Colors", exact=True).click()
    for part in ("siding", "trim"):
        expect(page.locator(f'[data-color="{part}"]').first).to_have_attribute(
            "title", "Shared first color"
        )
    # Another browser session reads the same server order.
    from django.test import Client

    reader = django_user_model.objects.create_user(username="palette-reader")
    client = Client()
    client.force_login(reader)
    assert (
        client.get("/designer/colors/").json()["colors"][0]["name"]
        == "Shared first color"
    )

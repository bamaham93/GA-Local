import pytest


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
def test_window_trim_and_shutters_are_independent_per_window(page, live_server):
    page.goto(live_server.url + "/designer/")
    page.get_by_role("button", name="Start Designing").click()
    page.get_by_role("button", name="Doors & Windows").click()

    windows = page.locator(".window-options")
    assert windows.count() == 2
    first, second = windows.nth(0), windows.nth(1)
    assert first.locator('[data-val="trim"]').get_attribute("aria-checked") == "true"
    assert second.locator('[data-val="trim"]').get_attribute("aria-checked") == "true"

    first.locator('[data-val="both"]').click()
    second.locator('[data-val="shutters"]').click()
    assert first.locator('[data-val="both"]').get_attribute("aria-checked") == "true"
    assert second.locator('[data-val="shutters"]').get_attribute("aria-checked") == "true"
    assert second.locator('[data-val="trim"]').get_attribute("aria-checked") == "false"

    # The 18x27 Mini Barn window can also have shutters, though its trim default remains off.
    page.locator('[data-style="mini-barn"]').click()
    page.locator('.wall-tab[data-wall="right"]').click()
    mini_window = page.locator(".window-options")
    assert mini_window.count() == 1
    mini_window.locator('[data-val="shutters"]').click()
    assert mini_window.locator('[data-val="shutters"]').get_attribute("aria-checked") == "true"

    page.locator('[data-acc="size"] .acc-head').click()
    page.locator('[data-size="10x20"]').click()
    page.locator('.wall-tab[data-wall="right"]').click()
    assert page.locator(".window-options [data-val='shutters']").get_attribute("aria-checked") == "true"

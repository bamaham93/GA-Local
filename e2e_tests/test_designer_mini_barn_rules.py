import pytest


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
def test_mini_barn_constraints_and_default_dimensions(page, live_server):
    page.goto(live_server.url + "/designer/")
    page.get_by_role("button", name="Start Designing").click()
    assert page.locator("#welcome").is_hidden()

    mini_barn = page.locator('[data-style="mini-barn"]')
    mini_barn.click()

    assert "4'" in page.locator("#panel").inner_text()
    assert page.get_by_role("radio", name="New England Deluxe").count() == 0
    assert page.locator("#sections section").nth(0).get_attribute("data-acc") == "size"

    page.get_by_role("button", name="Doors & Windows").click()
    page.locator('.wall-tab[data-wall="front"]').click()
    assert "do not allow doors or windows on the side walls" in page.locator("#panel").inner_text()
    assert page.locator(".add-btn").count() == 0

    expected = {
        "6x10": "Single Door",
        "8x16": "Single Door",
        "10x20": "5' Double Door",
        "12x20": "6' Double Door",
    }
    page.locator('[data-acc="size"] .acc-head').click()
    for size, door in expected.items():
        page.locator(f'[data-size="{size}"]').click()
        page.locator('.wall-tab[data-wall="left"]').click()
        assert door in page.locator(".op-list").inner_text()
        page.locator('.wall-tab[data-wall="right"]').click()
        assert '18" × 27" Window' in page.locator(".op-list").inner_text()

    # Customer door options must survive resizing while the standard opening changes with width.
    page.locator('.wall-tab[data-wall="left"]').click()
    page.locator('select[aria-label="Door material"]').select_option("fiberglass")
    page.locator('select[aria-label="Glass design"]').select_option("6lite")
    page.locator('[data-acc="size"] [data-size="10x24"]').click()

    assert "5' Double Door" in page.locator(".op-list").inner_text()
    assert page.locator('select[aria-label="Door material"]').input_value() == "fiberglass"
    assert page.locator('select[aria-label="Glass design"]').input_value() == "6lite"

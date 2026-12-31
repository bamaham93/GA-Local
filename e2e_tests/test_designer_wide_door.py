"""The 8' double door in the Designer's door list."""

import pytest
from playwright.sync_api import expect

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def test_eight_foot_double_door_can_be_added_to_a_wall_that_fits(page, live_server):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(live_server.url + "/designer/")
    page.get_by_role("button", name="Start Designing").click()
    page.get_by_role("button", name="Doors & Windows").click()

    page.locator('.wall-tab[data-wall="back"]').click()
    page.locator('[data-add="double8"]').click()
    row = page.locator(".op-row")
    expect(row).to_have_count(1)
    expect(row).to_contain_text("8' Double Door")
    expect(row).to_contain_text("Centered")
    # Only made in wood, so there is no material to choose.
    expect(row.locator("select")).to_have_count(0)

    # The 8' wide gables of a smaller shed can't hold it.
    page.locator('[data-acc="size"] .acc-head').click()
    page.locator('[data-size="8x16"]').click()
    page.locator('.wall-tab[data-wall="left"]').click()
    page.locator('[data-add="double8"]').click()
    expect(page.locator(".op-row")).to_have_count(0)
    expect(page.get_by_text("No room with the current clearances")).to_be_visible()
    assert errors == []

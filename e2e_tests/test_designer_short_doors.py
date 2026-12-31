"""Wood doors are made shorter to fit a low wall, with a warning. Fiberglass doors are not."""

import json

import pytest
from playwright.sync_api import expect

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def open_classic(page, live_server, inches):
    """A 12' wide Deluxe Classic with wall heights saved in this browser, on its empty back wall."""
    walls = {"styleWalls": {"classic": {"front": inches / 12, "back": inches / 12}}}
    page.add_init_script(
        f"localStorage.setItem('shed.settings.v1', {json.dumps(json.dumps(walls))})"
    )
    page.goto(live_server.url + "/designer/")
    page.get_by_role("button", name="Start Designing").click()
    page.locator('[data-style="classic"]').click()
    page.locator('[data-set="trimLevel"][data-val*="newengland"]').click()
    page.locator('[data-acc="size"] .acc-head').click()
    page.locator('[data-size="12x20"]').click()
    page.get_by_role("button", name="Doors & Windows").click()
    page.locator('.wall-tab[data-wall="back"]').click()


@pytest.mark.parametrize("inches,made", [(76, "70"), (69, "63")])
def test_deluxe_door_fits_a_low_classic_wall_with_a_warning(
    page, live_server, inches, made
):
    open_classic(page, live_server, inches)
    page.locator('[data-add="single"]').click()
    expect(page.locator(".op-row")).to_have_count(1)
    expect(page.locator("#toast")).to_contain_text(f'Door shortened to {made}"')
    warning = page.locator("[data-short-door]").filter(has_text="Back Wall")
    expect(warning).to_contain_text(f'made {made}" tall instead of 72"')

    # Fiberglass can't be cut down, so the door stays wood.
    material = page.locator('select[aria-label="Door material"]')
    material.select_option("fiberglass")
    expect(page.locator("#toast")).to_contain_text("can't be cut down")
    expect(material).to_have_value("wood")


def test_no_warning_at_the_usual_wall_height(page, live_server):
    open_classic(page, live_server, 78)
    page.locator('[data-add="single"]').click()
    expect(page.locator(".op-row")).to_have_count(1)
    expect(page.locator("[data-short-door]")).to_have_count(0)

"""Inventory Explorer controls, compact layout and restored filter state."""

import pytest
from playwright.sync_api import expect

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


@pytest.fixture
def explorer_data(client, django_user_model):
    from inventory.models import Shed, ShedOption

    client.force_login(django_user_model.objects.create_user("explorer", is_staff=True))
    for width in ("10", "12"):
        Shed.objects.create(
            serial=f"INV-{width}",
            width=width,
            length="16",
            style="M",
            status=Shed.Status.INVENTORY,
        )
    option = ShedOption.objects.create(name="Test Ridge Vent")
    return client.cookies["sessionid"].value, str(option.pk)


def test_explorer_controls(explorer_data, live_server, page):
    session, option = explorer_data
    page.context.add_cookies(
        [{"name": "sessionid", "value": session, "url": live_server.url}]
    )
    page.goto(f"{live_server.url}/reports/explorer/")
    count = page.locator("#count-display")
    expect(count).to_have_text("2")
    expect(page.locator("#active-filter-summary")).to_be_hidden()
    page.select_option("#f-width-op", "gt")
    page.select_option("#f-width", "10")
    expect(count).to_have_text("1")
    expect(page.locator("#explorer-tbody")).to_contain_text("INV-12")
    options = page.locator("#f-opt-all")
    expect(options).to_be_hidden()
    page.locator("#option-filters summary").click()
    options.select_option(option)
    expect(count).to_have_text("0")
    page.reload()
    expect(options).to_be_hidden()
    expect(page.locator("#option-summary")).to_contain_text("Required: Test Ridge Vent")
    expect(count).to_have_text("0")
    page.click("#reset-btn")
    expect(count).to_have_text("2")
    expect(page.locator("#option-summary")).not_to_contain_text("Test Ridge Vent")
    page.select_option("#f-scope", "sold")
    for width in (1280, 1024, 375):
        page.set_viewport_size({"width": width, "height": 900})
        page.select_option("#f-width-op", "gt")
        page.select_option("#f-month-op", "lt")
        for field in ("width", "length", "year", "month"):
            control = page.get_by_label(f"{field.title()} comparison")
            expect(control).to_be_visible()
            # The text area must fit a glyph after reserving arrow padding.
            assert control.evaluate(
                """el => {
                const css = getComputedStyle(el);
                return el.clientWidth - parseFloat(css.paddingLeft)
                    - parseFloat(css.paddingRight) >= parseFloat(css.fontSize);
            }"""
            )

"""Custom colors save back to CrossCut, and staff see delivery and site-prep prices."""

import pytest
from playwright.sync_api import expect

from .designer_helpers import designer_session_cookie
from .test_designer_import import in_database
from .test_designer_update import create_to_order, setup_store

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def sign_in(page, live_server, username):
    cookie = designer_session_cookie(username)
    setup_store(username)
    page.context.add_cookies(
        [{"name": "sessionid", "value": cookie, "url": live_server.url}]
    )


def update_shed(page, pk):
    page.get_by_role("button", name="Update shed").click()
    row = page.locator(f"tr#designer-shed-{pk}:target")
    error = page.locator("#source-error:visible")
    expect(row.or_(error)).to_be_visible(timeout=15000)
    assert not error.count(), error.text_content()
    # Let the page finish its requests before the test uses the database directly.
    page.wait_for_load_state("networkidle")


def test_custom_colors_update_the_source_shed(page, live_server):
    sign_in(page, live_server, "custom-colors")
    pk = create_to_order(page, live_server)
    url = f"{live_server.url}/inventory/sheds/{pk}/designer/"

    def colors():
        from inventory.models import Shed

        return Shed.objects.values_list("siding_color", "roofing_color").get(pk=pk)

    page.goto(url)
    page.wait_for_function("location.hash.includes('d=')")
    for part, shade in (("siding", "#123456"), ("roof", "#654321")):
        page.locator(f"[data-custom-color={part}]").evaluate(
            "(el, shade) => { el.value = shade;"
            " el.dispatchEvent(new Event('input', {bubbles: true}));"
            " el.dispatchEvent(new Event('change', {bubbles: true})); }",
            shade,
        )
    update_shed(page, pk)
    assert in_database(colors) == ("custom", "custom")

    # With no shade recorded, CrossCut's Custom choice survives two round trips.
    def forget_shade():
        from inventory.models import DesignerCreation

        DesignerCreation.objects.filter(shed_id=pk).delete()

    in_database(forget_shade)
    for _ in range(2):
        page.goto(url)
        page.wait_for_function("location.hash.includes('d=')")
        page.locator('[data-set="roof"]').first.dispatch_event("click")
        update_shed(page, pk)
        assert in_database(colors) == ("custom", "custom")


def test_delivery_prices_follow_zip_and_size_for_staff_only(page, live_server):
    def prices():
        from pos.models import DeliveryPriceGroup, SitePrepType, ZipDeliveryRate

        group = DeliveryPriceGroup.objects.create(
            name="E2E", wide_6_8="101.00", wide_10_12="202.00", bos="303.00"
        )
        ZipDeliveryRate.objects.create(
            zip_code="30008", delivery_price_group=group, site_prep_price_group=group
        )
        SitePrepType.objects.create(
            name="E2E Gravel", base_price="100.00", price_per_square_foot="1.00"
        )

    in_database(prices)
    page.goto(live_server.url + "/designer/")
    expect(page.locator("#delivery-estimate")).to_have_count(0)

    sign_in(page, live_server, "delivery-prices")
    page.goto(live_server.url + "/designer/")
    page.get_by_role("button", name="Start Designing").click()
    panel = page.locator("#delivery-estimate")
    expect(panel).to_contain_text("Enter the delivery ZIP code")
    page.locator("#zipLink").click()
    page.locator("#zipInput").fill("30008-1234")
    page.locator("#zipSave").click()
    expect(panel).to_contain_text("$202.00")
    expect(panel).to_contain_text("E2E Gravel")
    panel.scroll_into_view_if_needed()
    page.screenshot(path="/tmp/delivery.png")
    page.locator('[data-size="8x12"]').dispatch_event("click")
    expect(panel).to_contain_text("$101.00")

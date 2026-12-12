"""Old Floorplan Editor bookmarks open the Designer; later-stage layout fixes (#616)."""

import re

import pytest
from playwright.sync_api import expect

from .designer_helpers import designer_session_cookie
from .test_designer_import import in_database
from .test_designer_update import create_to_order, setup_store

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def test_bookmark_opens_designer_and_saves_layout_on_ordered_shed(page, live_server):
    cookie = designer_session_cookie("crosscut-floorplan")
    setup_store("crosscut-floorplan")
    page.context.add_cookies(
        [{"name": "sessionid", "value": cookie, "url": live_server.url}]
    )
    pk = create_to_order(page, live_server)

    def order_with_ramp():
        from inventory.models import Shed, ShedOption

        ramp = ShedOption.objects.create(name="Loading Ramp", is_locatable=True)
        shed = Shed.objects.get(pk=pk)
        shed.option_links.create(option=ramp, quantity=1)
        Shed.objects.filter(pk=pk).update(status="ordd")

    in_database(order_with_ramp)

    # The legacy bookmark lands in the Designer for the same shed. The
    # Designer may rewrite its address to /designer/#d=..., so check the
    # page's source shed rather than the exact path.
    page.goto(f"{live_server.url}/inventory/sheds/{pk}/floorplan/")
    expect(page).to_have_url(re.compile(r"/designer/"), timeout=10000)
    page.wait_for_function("location.hash.startsWith('#d=')")
    state = page.evaluate("JSON.parse(atob(location.hash.slice(3)))")
    assert state["sourceImport"]["source"]["shed_id"] == pk
    layout = page.get_by_role("button", name="Save layout")
    expect(layout).to_be_visible()
    expect(page.get_by_role("button", name="Update shed")).to_be_hidden()

    items = page.locator("#floorplan-items")
    expect(items).to_contain_text("0 of 1 placed")
    items.get_by_label("Location of Loading Ramp 1").select_option("interior")
    expect(items).to_contain_text("1 of 1 placed")
    layout.click()
    expect(page.locator("#source-done")).to_have_text("Layout saved.")

    def placements():
        from inventory.models import FloorplanPlacement, Shed

        shed = Shed.objects.get(pk=pk)
        return shed.status, list(
            FloorplanPlacement.objects.filter(
                shed=shed, option_assignment__option__name="Loading Ramp"
            ).values_list("wall", flat=True)
        )

    assert in_database(placements) == ("ordd", ["interior"])

    page.goto(f"{live_server.url}/inventory/sheds/{pk}/designer/")
    expect(page.get_by_role("button", name="Save layout")).to_be_visible()
    expect(page.locator("#floorplan-items")).to_contain_text("1 of 1 placed")
    page.get_by_role("button", name="Save layout").click()
    expect(page.locator("#source-done")).to_have_text("Layout saved.")

    # The legacy editor is still there for rollback.
    page.goto(f"{live_server.url}/inventory/sheds/{pk}/floorplan/legacy/")
    expect(page.locator("[data-legacy-floorplan]")).to_be_visible()

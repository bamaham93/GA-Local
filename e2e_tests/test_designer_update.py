"""Update a source shed from the Designer, a stale tab, and a shared link (#615)."""

import base64
import json

import pytest
from playwright.sync_api import expect

from .designer_helpers import designer_session_cookie
from .test_designer_import import in_database

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]

STATE = {
    "style": "a-frame",
    "width": 12,
    "length": 20,
    "walls": {
        "front": [
            {"type": "win18x27", "x": -4, "shutters": True},
            {"type": "win18x27", "x": 4, "shutters": False},
        ],
        "back": [],
        "left": [],
        "right": [],
    },
}


def setup_store(username):
    def setup():
        from django.contrib.auth.models import Group, User
        from inventory.models import ShedOption
        from stores.models import Store

        store = Store.objects.create(name="Designer Store", code="designer-store")
        User.objects.get(username=username).groups.add(
            Group.objects.create(name=f"Store: {store.name}")
        )
        for name in ["18x27 Window", "Window Trim", "Shutters"]:
            ShedOption.objects.create(name=name)

    in_database(setup)


def create_to_order(page, live_server):
    shared = base64.b64encode(json.dumps(STATE).encode()).decode()
    page.goto(f"{live_server.url}/designer/#d={shared}")
    page.get_by_role("button", name="Start Designing").click()
    page.wait_for_function(
        "location.hash.includes('d=') && document.querySelector('#sections').children.length"
    )
    page.get_by_role("button", name="Create in To Order").click()
    row = page.locator("tr:target")
    expect(row).to_be_visible()
    return int(row.get_attribute("id").removeprefix("designer-shed-"))


def shed_row(pk):
    def read():
        from inventory.models import Shed

        return list(Shed.objects.values_list("pk", "status"))

    return in_database(read)


def test_update_stale_tab_and_shared_link(page, browser, live_server):
    cookie = designer_session_cookie("crosscut-update")
    setup_store("crosscut-update")
    page.context.add_cookies(
        [{"name": "sessionid", "value": cookie, "url": live_server.url}]
    )
    pk = create_to_order(page, live_server)

    # Update in place keeps the record and its stage.
    page.goto(f"{live_server.url}/inventory/sheds/{pk}/designer/")
    update = page.get_by_role("button", name="Update shed")
    expect(update).to_be_visible()
    page.wait_for_function("location.hash.startsWith('#d=')")
    shared_hash = page.evaluate("location.hash")
    update.click()
    expect(page.locator(f"tr#designer-shed-{pk}:target")).to_be_visible()
    rows = shed_row(pk)
    assert rows == [(pk, "toord")]
    page.goto(f"{live_server.url}/inventory/sheds/{pk}/designer/")
    expect(page.get_by_role("button", name="Update shed")).to_be_visible()
    page.wait_for_function("location.hash.startsWith('#d=')")
    state = page.evaluate("JSON.parse(atob(location.hash.slice(3)))")
    assert [o["shutters"] for o in state["walls"]["front"]] == [True, False]
    page.get_by_role("button", name="Create in Wishlist").click()
    expect(page.locator("tr:target")).to_be_visible()
    assert len(shed_row(pk)) == 2

    # A stale tab cannot overwrite a colleague's newer save.
    page.goto(f"{live_server.url}/inventory/sheds/{pk}/designer/")
    expect(page.get_by_role("button", name="Update shed")).to_be_visible()

    def colleague_saves():
        from inventory.models import Shed

        shed = Shed.objects.get(pk=pk)
        shed.notes = "Customer moved delivery to Friday"
        shed.save()

    in_database(colleague_saves)
    page.get_by_role("button", name="Update shed").click()
    expect(page.get_by_role("alert")).to_contain_text("changed this shed")
    expect(page.get_by_role("button", name="Reload shed")).to_be_visible()
    expect(page.get_by_role("button", name="Create in Wishlist")).to_be_visible()

    # The same link in another browser has no source binding.
    other = browser.new_context()
    other.add_cookies([{"name": "sessionid", "value": cookie, "url": live_server.url}])
    shared = other.new_page()
    shared.goto(f"{live_server.url}/inventory/sheds/{pk}/designer/{shared_hash}")
    expect(shared.locator("#sections")).not_to_be_empty()
    expect(shared.get_by_role("button", name="Update shed")).to_be_hidden()
    other.close()


def test_ordered_shed_defaults_to_copy(page, live_server):
    cookie = designer_session_cookie("crosscut-ordered")
    setup_store("crosscut-ordered")
    page.context.add_cookies(
        [{"name": "sessionid", "value": cookie, "url": live_server.url}]
    )
    pk = create_to_order(page, live_server)

    def order():
        from inventory.models import Shed

        Shed.objects.filter(pk=pk).update(status="ordd")

    in_database(order)
    page.goto(f"{live_server.url}/inventory/sheds/{pk}/designer/")
    expect(page.locator("#source-summary")).to_contain_text("makes a copy")
    expect(page.get_by_role("button", name="Update shed")).to_be_hidden()
    expect(page.get_by_role("button", name="Create in Wishlist")).to_be_visible()

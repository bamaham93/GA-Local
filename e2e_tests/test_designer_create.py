"""Create from a customer design link, then reopen the exact row in the Designer."""

import base64
import json

import pytest
from playwright.sync_api import expect

from .designer_helpers import designer_session_cookie
from .test_designer_import import design_state, in_database

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


@pytest.mark.parametrize("stage", ["Wishlist", "To Order"])
def test_create_from_customer_design(page, live_server, stage):
    cookie = designer_session_cookie("crosscut-create")

    def setup():
        from django.contrib.auth.models import Group, User
        from inventory.models import ShedOption
        from stores.models import Store

        store = Store.objects.create(name="Designer Store", code="designer-store")
        User.objects.get(username="crosscut-create").groups.add(
            Group.objects.create(name=f"Store: {store.name}")
        )
        for name in ["18x27 Window", "Window Trim"]:
            ShedOption.objects.create(name=name)

    in_database(setup)
    page.context.add_cookies(
        [{"name": "sessionid", "value": cookie, "url": live_server.url}]
    )
    state = {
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
    shared = base64.b64encode(json.dumps(state).encode()).decode()
    page.goto(f"{live_server.url}/designer/#d={shared}")
    page.get_by_role("button", name="Start Designing").click()
    page.wait_for_function(
        "location.hash.includes('d=') && document.querySelector('#sections').children.length"
    )
    original = design_state(page)
    create = page.get_by_role("button", name=f"Create in {stage}")
    create.click()
    expect(page.get_by_role("alert")).to_contain_text("inventory option")
    assert design_state(page) == original

    def add_shutters():
        from inventory.models import ShedOption

        ShedOption.objects.create(name="Shutters")

    in_database(add_shutters)
    create.evaluate("button => { button.click(); button.click(); }")
    row = page.locator("tr:target")
    expect(row).to_be_visible()
    expect(row).to_contain_text("12")
    expect(row).to_contain_text("20")
    row.get_by_role("link", name="Open in 3D").click()
    expect(page.locator("#welcome")).to_be_hidden()
    page.wait_for_function("location.hash.startsWith('#d=')")
    reopened = design_state(page)
    for field in ("style", "colors", "walls", "width", "length"):
        assert reopened[field] == original[field]

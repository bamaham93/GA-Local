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


@pytest.mark.parametrize("stage", ["Wishlist", "To Order"])
def test_authorized_staff_designer_create_works_without_secure_context_uuid(
    page, live_server, stage
):
    """Staff use the same Designer page on HTTP hosts without crypto.randomUUID."""
    cookie = designer_session_cookie("crosscut-staff-create", staff=True)

    def setup():
        from django.contrib.auth.models import Group, User
        from inventory.models import ShedOption
        from stores.models import Store

        store = Store.objects.create(name="Staff Designer Store", code="staff-designer")
        user = User.objects.get(username="crosscut-staff-create")
        user.groups.add(Group.objects.create(name=f"Store: {store.name}"))
        for name in ("5ft Double Door", "18x27 Window", "Shutters", "Window Trim"):
            ShedOption.objects.create(name=name)

    in_database(setup)
    page.context.add_cookies(
        [{"name": "sessionid", "value": cookie, "url": live_server.url}]
    )
    # `randomUUID` is a secure-context-only API in the browser. The local
    # dev server is also commonly opened over HTTP through a LAN hostname.
    page.add_init_script(
        "Object.defineProperty(Crypto.prototype, 'randomUUID', {value: undefined});"
    )
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    state = {
        "style": "a-frame",
        "width": 12,
        "length": 20,
        "notes": "Original Designer note",
        "trimLevel": "signature",
        "sidingMaterial": "paint",
        "colors": {
            "siding": "paint:IrOre",
            "trim": "paint:LGray",
            "roof": "roof:CGray",
            "door": "match",
            "shutter": "paint:Black",
        },
        "walls": {
            "front": [
                {"type": "win18x27", "x": -4, "shutters": True, "windowTrim": True},
                {"type": "win18x27", "x": 4, "shutters": False, "windowTrim": False},
            ],
            "back": [],
            "left": [],
            "right": [],
        },
    }
    shared = base64.b64encode(json.dumps(state).encode()).decode()
    page.goto(f"{live_server.url}/designer/#d={shared}")
    page.get_by_role("button", name="Start Designing").click()
    create = page.get_by_role("button", name=f"Create in {stage}")
    expect(create).to_be_visible()
    create.click()
    assert not errors, errors
    row = page.locator("tr:target")
    expect(row).to_be_visible(timeout=10_000)
    shed_id = page.evaluate("location.hash.match(/designer-shed-(\\d+)/)?.[1]")
    row.get_by_role("link", name="Open in 3D").click()
    expect(page.locator("#welcome")).to_be_hidden()
    page.wait_for_function("location.hash.startsWith('#d=')")
    saved = design_state(page)
    assert saved["notes"] == "Original Designer note"
    assert [item["x"] for item in saved["walls"]["front"]] == [-4, 4]
    assert [item["shutters"] for item in saved["walls"]["front"]] == [True, False]
    assert [item["windowTrim"] for item in saved["walls"]["front"]] == [True, False]

    def edit_inventory_notes():
        from inventory.models import Shed

        Shed.objects.filter(pk=shed_id).update(notes="Updated CrossCut note")

    in_database(edit_inventory_notes)
    page.goto(f"{live_server.url}/inventory/sheds/{shed_id}/designer/")
    expect(page.locator("#welcome")).to_be_hidden()
    page.wait_for_function("location.hash.startsWith('#d=')")
    imported = design_state(page)
    assert imported["notes"] == "Updated CrossCut note"
    assert [item["x"] for item in imported["walls"]["front"]] == [-4, 4]
    assert [item["shutters"] for item in imported["walls"]["front"]] == [True, False]
    assert [item["windowTrim"] for item in imported["walls"]["front"]] == [True, False]

    # Standard trim must not turn into the paid Miratec option on a Mini Barn.
    page.locator('[data-style="mini-barn"]').click()
    page.wait_for_function(
        "JSON.parse(atob(location.hash.slice(3))).style === 'mini-barn'"
    )
    switched = design_state(page)
    windows = [
        opening
        for opening in [
            *(item for wall in switched["walls"].values() for item in wall),
            *(item["opening"] for item in switched["unplaced"]),
        ]
        if opening["type"].startswith("win")
    ]
    assert len(windows) == 2
    assert not any(window["windowTrim"] for window in windows)

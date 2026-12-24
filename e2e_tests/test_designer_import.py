"""Exercise real source launches and the browser-only guided placement flow."""

import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from playwright.sync_api import expect

from .designer_helpers import designer_session_cookie

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def in_database(fn):
    """Run database work outside Playwright's event-loop thread.

    Tests and the live server share one in-memory database, where SQLite refuses a
    write to any table a page is still reading. Each try is one transaction, so
    retrying cannot repeat part of the work.
    """

    def wrapped():
        from django.db import OperationalError, connections, transaction

        deadline = time.monotonic() + 10
        try:
            while True:
                try:
                    with transaction.atomic():
                        return fn()
                except OperationalError as error:
                    if "locked" not in str(error) or time.monotonic() > deadline:
                        raise
                    time.sleep(0.05)
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=1) as executor:
        return executor.submit(wrapped).result()


def source_shed(*, full=False):
    def create():
        from inventory.models import (
            FloorplanPlacement,
            Shed,
            ShedOption,
            ShedOptionAssignment,
        )

        shed = Shed.objects.create(
            serial="LS613001",
            width="6" if full else "12",
            length="10" if full else "20",
            style=Shed.Style.MINI_BARN if full else Shed.Style.A_FRAME,
            status=Shed.Status.TO_ORDER,
            siding_painted=True,
            siding_color="IrOre",
            trim_color="LGray",
            roofing_color="DBla",
        )
        window = ShedOption.objects.create(name="18x27 Window", is_locatable=True)
        windows = ShedOptionAssignment.objects.create(
            shed=shed, option=window, quantity=1 if full else 3
        )
        if full:
            door = ShedOption.objects.create(name="3ft Door", is_locatable=True)
            doors = ShedOptionAssignment.objects.create(
                shed=shed, option=door, quantity=2
            )
            for index, wall, y in [(1, "front", 0), (2, "back", 10)]:
                FloorplanPlacement.objects.create(
                    shed=shed,
                    option_assignment=doors,
                    placement_index=index,
                    wall=wall,
                    pos_x=3,
                    pos_y=y,
                )
        else:
            for index, offset in [(1, 4), (2, 16)]:
                FloorplanPlacement.objects.create(
                    shed=shed,
                    option_assignment=windows,
                    placement_index=index,
                    wall="left",
                    pos_x=0,
                    pos_y=offset,
                )
        shutter = ShedOption.objects.create(name="Shutters")
        ShedOptionAssignment.objects.create(shed=shed, option=shutter)
        return shed.pk

    return in_database(create)


def source_state(pk):
    def snapshot():
        from inventory.models import FloorplanPlacement, Shed, ShedOptionAssignment

        return {
            "shed": Shed.objects.filter(pk=pk).values().get(),
            "options": list(ShedOptionAssignment.objects.filter(shed_id=pk).values()),
            "placements": list(FloorplanPlacement.objects.filter(shed_id=pk).values()),
        }

    return in_database(snapshot)


def login(page, live_server):
    page.context.add_cookies(
        [
            {
                "name": "sessionid",
                "value": designer_session_cookie("import-viewer"),
                "url": live_server.url,
            }
        ]
    )


def design_state(page):
    return page.evaluate(
        "JSON.parse(decodeURIComponent(escape(atob(location.hash.slice(3)))))"
    )


def test_launch_preserves_two_positions_and_prompts_only_for_third(page, live_server):
    login(page, live_server)
    pk = source_shed()
    before = source_state(pk)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(f"{live_server.url}/inventory/edit_shed/{pk}")
    page.get_by_role("link", name="Open in 3D", exact=True).click()
    expect(page.locator("#dlgTitle")).to_have_text("18x27 Window · 3 of 3")
    expect(page.get_by_label("Placement wall")).to_have_value("front")
    expect(page.get_by_label("Placement offset")).to_have_value("0")
    page.get_by_role("button", name="Accept placement").click()
    expect(page.locator("#dialog")).to_be_hidden()
    windows = page.locator(".window-options")
    expect(windows).to_have_count(3)
    assert all(o["shutters"] for o in design_state(page)["walls"]["front"])
    windows.first.locator('[data-val="trim"]').click()
    state = design_state(page)
    assert [o["x"] for o in state["walls"]["front"]] == [6, -6, 0]
    assert [o["shutters"] for o in state["walls"]["front"]] == [False, True, True]
    # Reloading the working-copy URL must retain individual changes.
    page.reload()
    expect(page.locator("#importNotice")).to_contain_text("CrossCut is unchanged")
    assert not design_state(page)["walls"]["front"][0]["shutters"]
    assert source_state(pk) == before
    # The wishlist row launches the same source, starting a fresh working copy.
    page.goto(live_server.url + "/inventory/wishlist")
    page.locator(f'a[href="/inventory/sheds/{pk}/designer/"]').click()
    expect(page.locator("#dlgTitle")).to_have_text("18x27 Window · 3 of 3")
    page.get_by_role("link", name="Cancel import", exact=True).click()
    expect(page.locator("#openIn3D")).to_be_visible()
    assert source_state(pk) == before
    assert errors == []


def test_full_mini_barn_retains_unplaced_window(page, live_server):
    login(page, live_server)
    pk = source_shed(full=True)
    before = source_state(pk)
    page.goto(f"{live_server.url}/inventory/sheds/{pk}/designer/")
    expect(page.locator("#dlgBody")).to_contain_text("No legal location")
    expect(page.get_by_role("button", name="Accept placement")).to_be_disabled()
    assert page.get_by_label("Placement wall").locator("option").count() == 2
    page.get_by_role("button", name="Keep unplaced").click()
    expect(page.locator("#dialog")).to_be_hidden()
    assert design_state(page)["unplaced"][0]["opening"]["type"] == "win18x27"
    # Free one gable, then place the retained occurrence.
    page.locator('.wall-tab[data-wall="right"]').click()
    page.get_by_role("button", name="Remove", exact=True).click()
    page.get_by_role("button", name="Place 1 remaining feature").click()
    expect(page.get_by_label("Placement wall")).to_have_value("right")
    page.get_by_role("button", name="Accept placement").click()
    assert design_state(page)["unplaced"] == []
    assert source_state(pk) == before


def test_unsaved_edit_can_cancel_open_saved_or_explicitly_save(page, live_server):
    login(page, live_server)
    pk = source_shed()
    before = source_state(pk)
    page.goto(f"{live_server.url}/inventory/edit_shed/{pk}")
    page.locator("#id_notes").fill("Keep this draft")
    page.locator("#openIn3D").click()
    expect(page.locator("#designerSavePrompt")).to_be_visible()
    page.locator("[data-designer-cancel]").click()
    expect(page.locator("#id_notes")).to_have_value("Keep this draft")
    assert source_state(pk) == before
    page.locator("#openIn3D").click()
    with page.expect_popup() as popup:
        page.get_by_role("link", name="Open saved version", exact=True).click()
    popup.value.close()
    expect(page.locator("#id_notes")).to_have_value("Keep this draft")
    assert source_state(pk) == before
    page.locator("#openIn3D").click()
    page.get_by_role("button", name="Save and open in 3D").click()
    expect(page.locator("#importNotice")).to_contain_text("Working copy")
    assert source_state(pk)["shed"]["notes"] == "Keep this draft"


@pytest.mark.parametrize("style", ["QUAKER", "MONTEREY", "STUDIO"])
def test_low_wall_styles_take_a_standard_door_on_every_wall(page, live_server, style):
    """Quaker and Studio back walls are 6 feet; standard doors are made to fit."""

    def create():
        from inventory.models import Shed

        return Shed.objects.create(
            serial="LS613002",
            width="12",
            length="20",
            style=getattr(Shed.Style, style),
            status=Shed.Status.TO_ORDER,
        ).pk

    login(page, live_server)
    pk = in_database(create)
    page.goto(f"{live_server.url}/inventory/sheds/{pk}/designer/")
    for wall in ("front", "back", "left", "right"):
        page.locator(f'.wall-tab[data-wall="{wall}"]').click()
        page.locator('[data-add="double6"]').click()
        expect(page.locator(".op-name")).to_contain_text("6' Double Door")
    walls = design_state(page)["walls"]
    assert {wall: [o["type"] for o in doors] for wall, doors in walls.items()} == {
        wall: ["double6"] for wall in ("front", "back", "left", "right")
    }

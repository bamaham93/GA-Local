"""Fiberglass and pre-hung doors can be added to new designs and CrossCut sheds."""

import pytest
from playwright.sync_api import expect

from .designer_helpers import designer_session_cookie
from .test_designer_import import design_state, in_database

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]

BUTTONS = {
    "fg-single": ("single", "slab"),
    "fg-double5": ("double5", "slab"),
    "fg-double6": ("double6", "slab"),
    "ph-single76": ("single", "ph76"),
    "ph-single80": ("single", "ph80"),
    "ph-double5": ("double5", "ph76"),
    "ph-double6": ("double6", "ph80"),
}


def open_wall(page, wall):
    if not page.locator('[data-acc="doors"].open').count():
        page.locator('[data-acc="doors"] .acc-head').click()
    page.locator(f'.wall-tab[data-wall="{wall}"]').click()


def clear_wall(page):
    while page.locator("[data-remove]").count():
        page.locator("[data-remove]").first.click()


def crosscut_shed(user, *, deluxe):
    """A shed entered in CrossCut, with one standard door and no 3D design."""

    def create():
        from django.contrib.auth.models import Group, User
        from inventory.models import Shed, ShedOption, ShedOptionAssignment
        from stores.models import Store

        store = Store.objects.create(name="Door Store", code="door-store")
        User.objects.get(username=user).groups.add(
            Group.objects.create(name=f"Store: {store.name}")
        )
        door = None
        # Earlier browser tests flush the catalog that the migrations seed.
        for name, code, mapping in (
            ("3' Test Door", "SONED3" if deluxe else "SPOD3", ""),
            ("3' Prehung Test Door", "SOD36X76", ""),
            ("5' Prehung Test Door", "SOD5", ""),
            ("3' Prehung 80 Test Door", None, "single.fiberglass.standard.ph80"),
            ('6" Test Raise', "SORW6", ""),
            ('12" Test Raise', "SORW12", ""),
        ):
            existing = ShedOption.objects.filter(designer_mapping=mapping).first()
            option = (mapping and existing) or ShedOption.objects.create(
                name=name, code=code, designer_mapping=mapping
            )
            door = door or option
        shed = Shed.objects.create(
            serial="LS613002",
            width="12",
            length="20",
            style=Shed.Style.A_FRAME,
            status=Shed.Status.TO_ORDER,
            store=store,
            NED=deluxe,
            siding_painted=True,
            siding_color="IrOre",
            trim_color="LGray",
            roofing_color="DBla",
        )
        ShedOptionAssignment.objects.create(shed=shed, option=door)
        return shed.pk

    return in_database(create)


def assigned_codes(pk):
    def read():
        from inventory.models import ShedOptionAssignment

        return {
            (link.option.code or link.option.designer_mapping): link.quantity
            for link in ShedOptionAssignment.objects.filter(shed_id=pk)
        }

    return in_database(read)


def open_crosscut_shed(page, live_server, pk):
    page.goto(f"{live_server.url}/inventory/sheds/{pk}/designer/")
    page.get_by_role("button", name="Accept placement").click()
    expect(page.locator("#dialog")).to_be_hidden()
    open_wall(page, "front")


def test_every_button_adds_its_door_to_a_new_design(page, live_server):
    page.goto(f"{live_server.url}/designer/")
    page.get_by_role("button", name="Start Designing").click()
    open_wall(page, "front")
    for button, (kind, hung) in BUTTONS.items():
        clear_wall(page)
        page.locator(f'[data-add-door="{button}"]').click()
        [door] = design_state(page)["walls"]["front"]
        assert (door["type"], door["finish"], door["hung"]) == (
            kind,
            "fiberglass",
            hung,
        )
        expect(page.get_by_label("Glass design")).to_be_visible()
    assert design_state(page)["wallRaise"] == 6

    # The plain buttons still add wood doors.
    clear_wall(page)
    page.locator('[data-add="single"]').click()
    assert design_state(page)["walls"]["front"][0]["finish"] == "wood"


def test_mini_barn_never_gets_a_door_too_tall_for_it(page, live_server):
    page.goto(f"{live_server.url}/designer/")
    page.get_by_role("button", name="Start Designing").click()
    page.locator('[data-style="mini-barn"]').click()
    open_wall(page, "left")
    clear_wall(page)
    page.locator('[data-add-door="ph-single80"]').click()
    expect(page.locator("#toast")).to_contain_text("too tall")
    assert all(o["hung"] == "slab" for o in design_state(page)["walls"]["left"])


@pytest.mark.parametrize(
    "deluxe, hung, wall_raise",
    [
        (False, "ph76", 6),
        (False, "ph80", 6),
        (True, "ph76", 6),
        (True, "ph80", 12),
    ],
)
@pytest.mark.parametrize("how", ["dropdown", "button"])
def test_crosscut_shed_takes_a_prehung_door(
    page, live_server, deluxe, hung, wall_raise, how
):
    """The door used to drop off the wall when it needed a wall raise."""
    cookie = designer_session_cookie("prehung")
    page.context.add_cookies(
        [{"name": "sessionid", "value": cookie, "url": live_server.url}]
    )
    pk = crosscut_shed("prehung", deluxe=deluxe)
    open_crosscut_shed(page, live_server, pk)
    if how == "dropdown":
        page.get_by_label("Door material").select_option("fiberglass")
        page.get_by_label("Slab or pre-hung").select_option(hung)
    else:
        clear_wall(page)
        page.locator(f'[data-add-door="ph-single{hung[2:]}"]').click()

    state = design_state(page)
    [door] = state["walls"]["front"]
    assert (door["finish"], door["hung"]) == ("fiberglass", hung)
    assert not state["unplaced"]
    assert (state.get("wallRaise") or 0) == wall_raise
    if wall_raise:
        expect(page.locator("#toast")).to_contain_text(
            f'wall raise set to {wall_raise}"'
        )

    page.get_by_role("button", name="Update shed").click()
    expect(page.locator(f"tr#designer-shed-{pk}:target")).to_be_visible()
    code = "SOD36X76" if hung == "ph76" else "single.fiberglass.standard.ph80"
    expected = {code: 1}
    if wall_raise:
        expected[f"SORW{wall_raise}"] = 1
    assert assigned_codes(pk) == expected


def login(page, live_server):
    cookie = designer_session_cookie("prehung")
    page.context.add_cookies(
        [{"name": "sessionid", "value": cookie, "url": live_server.url}]
    )


def test_five_foot_prehung_door_raises_a_side_wall_and_saves_as_sod5(page, live_server):
    login(page, live_server)
    pk = crosscut_shed("prehung", deluxe=False)
    open_crosscut_shed(page, live_server, pk)
    clear_wall(page)
    page.locator('[data-add-door="ph-double5"]').click()
    # Only sold without glass.
    assert page.get_by_label("Glass design").locator("option").count() == 1
    assert design_state(page)["wallRaise"] == 6
    page.get_by_role("button", name="Update shed").click()
    expect(page.locator(f"tr#designer-shed-{pk}:target")).to_be_visible()
    assert assigned_codes(pk) == {"SOD5": 1, "SORW6": 1}


def test_five_foot_prehung_door_needs_no_raise_on_a_gable(page, live_server):
    login(page, live_server)
    pk = crosscut_shed("prehung", deluxe=False)
    open_crosscut_shed(page, live_server, pk)
    open_wall(page, "left")
    page.locator('[data-add-door="ph-double5"]').click()
    state = design_state(page)
    assert [o["hung"] for o in state["walls"]["left"]] == ["ph76"]
    assert not state.get("wallRaise")


def test_crosscut_shed_that_already_has_sod5_opens_with_the_door(page, live_server):
    login(page, live_server)
    pk = crosscut_shed("prehung", deluxe=False)

    def swap():
        from inventory.models import ShedOption, ShedOptionAssignment

        ShedOptionAssignment.objects.filter(shed_id=pk).update(
            option=ShedOption.objects.get(code="SOD5")
        )

    in_database(swap)
    open_crosscut_shed(page, live_server, pk)
    [door] = [o for wall in design_state(page)["walls"].values() for o in wall]
    assert (door["type"], door["hung"]) == ("double5", "ph76")


def test_removing_the_dormer_raises_the_walls_and_keeps_the_door(page, live_server):
    login(page, live_server)
    pk = crosscut_shed("prehung", deluxe=True)

    def add_dormer():
        from inventory.models import Shed, ShedOption, ShedOptionAssignment

        dormer = ShedOption.objects.filter(code="SOTD").first()
        ShedOptionAssignment.objects.create(
            shed_id=pk,
            option=dormer or ShedOption.objects.create(name="Test Dormer", code="SOTD"),
        )
        Shed.objects.filter(pk=pk).update(style=Shed.Style.CAPE_COD)

    in_database(add_dormer)
    open_crosscut_shed(page, live_server, pk)
    clear_wall(page)
    page.locator('[data-add-door="ph-double5"]').click()
    state = design_state(page)
    assert state["dormer"] == "transom"
    assert len(state["walls"]["front"]) == 1
    assert not state.get("wallRaise")

    page.locator("[data-set='dormer'][data-val='\"none\"']").click()
    state = design_state(page)
    assert [o["hung"] for o in state["walls"]["front"]] == ["ph76"]
    assert not state["unplaced"]
    assert state["wallRaise"] == 6
    expect(page.locator("#toast")).to_contain_text('wall raise set to 6"')


def test_recorded_36x76_door_stays_on_a_side_wall_with_a_reminder(page, live_server):
    login(page, live_server)
    pk = crosscut_shed("prehung", deluxe=False)

    def swap():
        from inventory.models import ShedOption, ShedOptionAssignment

        ShedOptionAssignment.objects.filter(shed_id=pk).update(
            option=ShedOption.objects.get(code="SOD36X76")
        )

    in_database(swap)
    open_crosscut_shed(page, live_server, pk)
    state = design_state(page)
    assert [o["hung"] for o in state["walls"]["front"]] == ["ph76"]
    assert not state.get("wallRaise")
    expect(page.locator("#panel")).to_contain_text("Check the wall raise")

    # Unrelated changes leave it alone.
    open_wall(page, "back")
    page.locator('[data-add="win18x27"]').click()
    state = design_state(page)
    assert [o["hung"] for o in state["walls"]["front"]] == ["ph76"]
    assert not state["unplaced"]
    assert not state.get("wallRaise")

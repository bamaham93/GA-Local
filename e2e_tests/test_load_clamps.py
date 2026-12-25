"""Clamp suggestions on Load Review, in a browser."""

import re

import pytest
from delivery.models import ClampDecision
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from inventory.models import ShedHeightProfile, TruckLoad
from playwright.sync_api import expect

from .designer_helpers import designer_session_cookie
from .test_designer_import import in_database
from .test_load_real_view import make_shed, stop_drawing

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def make_load():
    # Peaks from the 2024 catalog. A flushed test database has lost the seeded ones.
    for style, width, feet in (("AFram", "8", "8.09"), ("Class", "10", "10.11")):
        ShedHeightProfile.objects.update_or_create(
            style=style, width=width, defaults={"base_height_ft": feet}
        )
    load = TruckLoad.objects.create(load_number=94, year=2026)
    return load, [
        make_shed(load, "LS264172", "AFram", "8", "8", "top").pk,
        make_shed(load, "LS264171", "Class", "10", "10").pk,
        make_shed(load, "LS264170", "AFram", "8", "16", NED=True).pk,
    ]


@pytest.fixture
def review(page, live_server):
    load, ids = in_database(make_load)
    cookie = designer_session_cookie("clamp-reviewer", staff=True)
    page.context.add_cookies(
        [{"name": "sessionid", "value": cookie, "url": live_server.url}]
    )

    def promote():
        user = get_user_model().objects.get(username="clamp-reviewer")
        user.groups.add(Group.objects.get_or_create(name="Management")[0])

    in_database(promote)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(f"{live_server.url}/delivery/loads/{load.pk}/review/")
    yield page, ids
    assert errors == []


def suggestion(page, pk):
    return page.locator(f'[data-clamp-suggestion="{pk}"]')


def edges(page):
    """Red edges in the drawing, by shed."""
    return page.evaluate(
        """async () => {
      const { LoadScene } = await import('/static/delivery/load_scene.js');
      const url = document.getElementById('load-real-view').dataset.url;
      const facts = await (await fetch(url)).json(), scene = new LoadScene();
      scene.setModels(facts);
      const view = document.createElement('div');
      view.style.cssText = 'width:600px;height:400px;position:relative';
      document.body.append(view);
      scene.attach(view, document.createElement('div'), facts.plan, { clamps: true });
      const found = Object.fromEntries([...scene.items.values()].map(i => [i.tag.querySelector('strong').textContent,
        i.edge ? i.edge.children.map(bar => { const p = bar.getWorldPosition(i.edge.position.clone()); return [p.x, p.z]; }) : null]));
      scene.dispose(); view.remove();
      return found;
    }"""
    )


def test_suggestions_explain_themselves_and_change_nothing(review):
    page, (top, wide, narrow) = review
    expect(suggestion(page, top)).to_contain_text(
        "Clamps required. Shingle roof on the top deck"
    )
    expect(suggestion(page, wide)).to_contain_text("past each side of LS264172")
    expect(suggestion(page, wide)).to_contain_text("lower deck 14' 4\" to spare")
    expect(suggestion(page, narrow)).to_contain_text(
        "Review. Looks sheltered behind LS264171"
    )
    for pk in (top, wide, narrow):
        assert page.locator(f"#clamp-{pk}").input_value() == "unset"
    assert in_database(ClampDecision.objects.count) == 0
    marked = edges(page)
    assert marked["LS264170"] is None
    # On the leading edge, both sides. The lower deck starts at 10 ft.
    assert all(9 < x < 11 for x, _ in marked["LS264171"])
    assert (
        min(z for _, z in marked["LS264171"])
        < -4
        < 4
        < max(z for _, z in marked["LS264171"])
    )
    page.get_by_role("button", name="Schematic").click()
    expect(suggestion(page, wide)).to_be_visible()


def test_no_clamps_against_the_suggestion_needs_a_reason(review):
    page, (_, wide, _) = review
    expect(suggestion(page, wide)).to_contain_text("Clamps required")
    choice = page.locator(f"#clamp-{wide}")
    form = page.locator(f'[data-clamp-reason="{wide}"]')
    choice.select_option("no")
    expect(form).to_be_visible()
    form.get_by_role("button", name="Cancel").click()
    expect(form).to_be_hidden()
    assert choice.input_value() == "unset"
    choice.select_option("no")
    form.locator("input").fill("Hauler is tarping this one")
    form.get_by_role("button", name="Save").click()
    expect(page.locator("#shed-plan-status")).to_have_text("Saved")
    expect(page.locator(f"#clamp-{wide}")).to_have_value("no")
    page.locator(f"#clamp-history-{wide} summary").click()
    expect(page.locator(f"#clamp-history-{wide}")).to_contain_text(
        "Hauler is tarping this one"
    )
    expect(suggestion(page, wide)).to_have_class(re.compile("text-danger"))
    saved = in_database(lambda: ClampDecision.objects.values().get())
    assert (saved["choice"], saved["suggestion"]) == ("no", "required")
    assert "past each side of LS264172" in saved["suggestion_reason"]


def test_moving_a_shed_asks_for_a_recheck(review):
    page, (_, wide, narrow) = review
    expect(suggestion(page, wide)).to_contain_text("Clamps required")
    page.locator(f"#clamp-{wide}").select_option("yes")
    expect(page.locator("#shed-plan-status")).to_have_text("Saved")
    row = page.locator(f"#shed-position-{wide}")
    expect(row).not_to_contain_text("Recheck")
    page.locator(f"#aft-{wide}").click()
    expect(row).to_contain_text("Recheck")
    expect(page.locator(f"#clamp-{wide}")).to_have_value("yes")
    # The suggestion now compares it with its new neighbor.
    expect(suggestion(page, wide)).to_contain_text("LS264170")
    expect(suggestion(page, narrow)).to_contain_text("LS264172")
    row.get_by_role("button", name="Still correct").click()
    expect(row).not_to_contain_text("Recheck")
    assert in_database(ClampDecision.objects.count) == 2


def test_without_suggestions_the_planner_can_still_choose(review):
    page, (_, wide, _) = review
    stop_drawing(page)
    page.reload()
    expect(suggestion(page, wide)).to_contain_text("Review the clamps yourself")
    page.locator(f"#clamp-{wide}").select_option("yes")
    expect(page.locator("#shed-plan-status")).to_have_text("Saved")
    assert in_database(lambda: ClampDecision.objects.get().suggestion) == ""

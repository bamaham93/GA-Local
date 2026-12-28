"""Space between items on Load Review, in a browser."""

import pytest
from inventory.models import TruckLoad
from playwright.sync_api import expect

from .designer_helpers import designer_session_cookie
from .test_designer_import import in_database
from .test_load_clamps import review  # noqa: F401
from .test_load_real_view import make_shed, stop_drawing

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def test_a_gap_under_six_inches_is_flagged(review):  # noqa: F811
    page, (_, wide, _) = review
    panel = page.locator("#load-spacing")
    expect(panel.locator("summary")).to_contain_text("All clear")
    panel.locator("summary").click()
    rows = panel.locator("tbody tr")
    expect(rows).to_have_count(3)
    expect(rows.nth(1)).to_contain_text("LS264171 → LS264170")
    expect(rows.nth(1)).to_contain_text('6" roof ahead + 7" own roof + 6" gap')
    expect(rows.nth(2)).to_contain_text("to spare behind the last roof")

    # Clamps go on the leading eave, so the room is ahead of the shed that has them.
    expect(rows.nth(0)).not_to_contain_text("clamps")
    page.locator(f"#clamp-{wide}").select_option("yes")
    expect(rows.nth(0)).to_contain_text('6" clamps')
    expect(rows.nth(1)).not_to_contain_text("clamps")

    page.get_by_role("button", name="Edit length defaults").click()
    expect(page.get_by_label("Signature eaves per side (inches)")).to_have_value("6")
    gap = page.get_by_label("Gap between consecutive items (inches)")
    gap.fill("3")
    gap.blur()
    expect(rows.nth(1)).to_contain_text('Too tight. Add 3" to keep 6" clear')
    expect(panel.locator("summary")).to_contain_text("to fix")


def test_a_failed_check_says_so(review):  # noqa: F811
    page, _ = review
    stop_drawing(page)
    page.reload()
    expect(page.locator("#load-spacing")).to_contain_text("could not be checked")


# What is really on screen: each shed's model and the room drawn around it, in inches.
MEASURE = """async () => {
  const { LoadScene } = await import('/static/delivery/load_scene.js');
  const THREE = await import('/static/shed_designer/vendor/three.module.min.js');
  const facts = await (await fetch(document.getElementById('load-real-view').dataset.url)).json();
  const scene = new LoadScene(), view = document.createElement('div');
  view.style.cssText = 'width:600px;height:400px;position:relative';
  document.body.append(view);
  scene.setModels(facts);
  scene.attach(view, document.createElement('div'), facts.plan);
  const size = (object) => {
    const { min, max } = new THREE.Box3().setFromObject(object);
    return { front: min.x * 12, rear: max.x * 12, bottom: min.y * 12, top: max.y * 12 };
  };
  const named = (name) => scene.load.children.filter((o) => o.name === name).map(size);
  const found = { sheds: [...scene.items.values()].map((item) => size(item.group)),
    ahead: named('gap-ahead'), behind: named('gap-behind'), clamps: named('clamp-room'),
    deck: facts.plan.decks[1].height_inches };
  scene.dispose(); view.remove();
  return found;
}"""


@pytest.mark.parametrize("clamps", [False, True])
def test_drawn_roofs_never_touch_and_the_gap_is_drawn_at_the_eaves(
    page, live_server, clamps
):
    """The reported load: one Deluxe shed ahead of two Signature sheds."""

    def make():
        load = TruckLoad.objects.create(load_number=95, year=2026)
        sheds = [
            make_shed(load, "LS264173", "M", "8", "8", NED=True),
            make_shed(load, "LS264175", "AFram", "8", "10"),
            make_shed(load, "LS264174", "Quak", "10", "10"),
        ]
        if clamps:
            load.item_configs = {
                f"shed_{shed.pk}": {"clamps_required": True} for shed in sheds
            }
            load.save()
        return load

    load = in_database(make)
    cookie = designer_session_cookie("spacing-reviewer", staff=True)
    page.context.add_cookies(
        [{"name": "sessionid", "value": cookie, "url": live_server.url}]
    )
    page.goto(f"{live_server.url}/delivery/loads/{load.pk}/review/")
    expect(page.locator("#load-spacing summary")).to_contain_text("All clear")
    drawn = page.evaluate(MEASURE)
    sheds, room = drawn["sheds"], 12 if clamps else 6
    assert len(sheds) == 3
    # Allowances are whole inches, so the drawing can be up to an inch off.
    for ahead, own in zip(sheds, sheds[1:]):
        assert own["front"] - ahead["rear"] == pytest.approx(room, abs=1.05)
    assert sheds[0]["front"] - 120 == pytest.approx(room, abs=1)

    # The gap is drawn up at the roof edge it protects, reaching above the roof.
    assert (len(drawn["ahead"]), len(drawn["behind"])) == (3, 2)
    for shed, gap in zip(sheds, drawn["ahead"]):
        assert gap["rear"] == pytest.approx(shed["front"] - (6 if clamps else 0), abs=1)
        assert gap["bottom"] > drawn["deck"] + 48
        assert gap["top"] == pytest.approx(shed["top"] + 6, abs=2)
    for shed, gap in zip(sheds, drawn["behind"]):
        assert gap["front"] == pytest.approx(shed["rear"], abs=1)
    assert len(drawn["clamps"]) == (3 if clamps else 0)
    for shed, clamp in zip(sheds, drawn["clamps"]):
        assert clamp["rear"] == pytest.approx(shed["front"], abs=1)

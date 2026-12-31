"""The Designer's Site view: a gravel pad fitted to the shed, on sloping ground."""

import re

import pytest
from playwright.sync_api import expect

from .designer_helpers import designer_session_cookie

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]

# Builds a site with the page's own module and reads its sizes back from the drawing.
MEASURE = """async ([floor, options]) => {
    const { buildSite, DEFAULT_SITE } = await import(document.querySelector('link[href*="/site.js"]').href);
    const site = buildSite(floor, { ...DEFAULT_SITE, ...options });
    const corners = (name) => {
        const found = [];
        site.children[1].traverse((o) => {
            if (o.name !== name) return;
            const p = o.geometry.attributes.position;
            for (let i = 0; i < p.count; i++) found.push([p.getX(i), p.getY(i), p.getZ(i)]);
        });
        return found;
    };
    const range = (points, axis) => points.length
        ? [Math.min(...points.map((p) => p[axis])), Math.max(...points.map((p) => p[axis]))].map((v) => Math.round(v * 1000) / 1000)
        : null;
    const stone = corners('stone'), top = stone.filter((p) => Math.abs(p[1]) < 1e-6);
    const walls = site.children.filter((o) => o.name === 'wall' && o.geometry.type === 'BoxGeometry');
    const sides = walls.filter((o) => o.geometry.parameters.width > 1);
    let bad = 0;
    site.traverse((o) => {
        if (o.geometry) for (const v of o.geometry.attributes.position.array) if (!Number.isFinite(v)) bad++;
    });
    return {
        top: [range(top, 0), range(top, 2)],
        foot: [range(stone, 0), range(stone, 2)],
        depth: range(stone, 1),
        fill: corners('fill').length > 0,
        sides: [...new Set(sides.map((o) => [
            Math.sign(o.position.z),
            Math.round((o.position.x - o.geometry.parameters.width / 2) * 1000) / 1000,
            Math.round((o.position.x + o.geometry.parameters.width / 2) * 1000) / 1000,
        ].join()))].sort(),
        bad,
    };
}"""


@pytest.fixture
def site(page, live_server):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(f"{live_server.url}/designer/?view=site")
    page.get_by_role("button", name="Start Designing").click()
    expect(page.locator("#sitePanel")).to_be_visible()
    yield page
    assert errors == []


def measure(page, length=16, width=10, **options):
    return page.evaluate(MEASURE, [{"length": length, "width": width}, options])


def picture(page):
    page.wait_for_timeout(300)
    return page.locator("#stage canvas").evaluate("el => el.toDataURL()")


@pytest.mark.parametrize("length,width", [(16, 10), (12, 8), (36, 12)])
def test_gravel_extends_six_inches_at_the_top_of_the_pile(site, length, width):
    x, z = length / 2 + 0.5, width / 2 + 0.5
    for drop in (0, 16, 36):
        size = measure(site, length, width, drop=drop)
        assert size["top"] == [[-x, x], [-z, z]]
        # The pile spreads to a foot wider on every side at its base, six inches down.
        assert size["foot"] == [[-x - 1, x + 1], [-z - 1, z + 1]]
        assert size["depth"] == [-0.5, 0]
        assert size["fill"] == (drop > 0)
        assert size["bad"] == 0


def test_pad_turns_with_the_slope(site):
    # Sizes are measured along the slope, so a yard falling to the front runs across the 10 ft width.
    assert measure(site, slope="front")["top"] == [[-5.5, 5.5], [-8.5, 8.5]]
    assert measure(site, slope="left")["top"] == [[-8.5, 8.5], [-5.5, 5.5]]


def test_retaining_wall_returns_follow_grade_and_cut_plane(site):
    assert measure(site)["sides"] == []
    # A 16 inch drop over 16 ft meets the pad six feet uphill of center.
    done = measure(site, wall=True)
    assert done["sides"] == ["-1,-6,8.5", "1,-6,8.5"]
    assert measure(site, wall=True, stage="cut")["sides"] == ["-1,-6,8.5"]
    # On a gentler slope the whole pad is above the lawn, so the wall runs its full length.
    assert measure(site, wall=True, drop=11)["sides"] == ["-1,-8.5,8.5", "1,-8.5,8.5"]


def test_controls_and_messages(site):
    page = site
    expect(page.locator("#siteNotice")).to_contain_text("additional site prep charge")
    expect(page.locator("#siteGrade")).to_have_text(
        "Measured across the shed’s 16 ft length · 8.33% grade"
    )
    page.get_by_role("button", name="12″").click()
    expect(page.locator("#siteNotice")).to_contain_text("only above 12 inches")
    expect(page.locator("#siteGuide")).to_contain_text("12″ drop")
    page.get_by_label("The yard falls").select_option("front")
    expect(page.locator("#siteGrade")).to_contain_text("10 ft width")
    page.get_by_label("Show measurements").uncheck()
    expect(page.locator("#siteGuide")).to_be_hidden()

    page.get_by_label("Retaining wall reference").check()
    expect(page.locator("#siteReference")).to_be_visible()
    page.get_by_role("button", name="Inspect wall cutaway").click()
    expect(page.locator("#siteGuide")).to_contain_text("Rebar pin")

    page.get_by_role("tab", name="3D").click()
    for hidden in ("#sitePanel", "#siteGuide", "#siteReference"):
        expect(page.locator(hidden)).to_be_hidden()


def test_each_stage_and_setting_changes_the_picture(site):
    page = site
    seen = [picture(page)]
    for action in (
        lambda: page.get_by_label("Show shed").uncheck(),
        lambda: page.get_by_role("button", name="Cutaway", exact=True).click(),
        lambda: page.get_by_role("button", name="Original yard").click(),
        lambda: page.get_by_role("button", name="20″").click(),
        lambda: page.get_by_label("The yard falls").select_option("back"),
        lambda: page.get_by_role("button", name="Side view").click(),
    ):
        action()
        seen.append(picture(page))
    assert len(set(seen)) == len(seen)


def test_three_d_view_is_unchanged_after_visiting_the_site(page, live_server):
    page.goto(f"{live_server.url}/designer/")
    page.get_by_role("button", name="Start Designing").click()
    expect(page.locator("#stage canvas")).to_be_visible()
    before = picture(page)
    page.get_by_role("tab", name="Site").click()
    assert picture(page) != before
    page.get_by_role("tab", name="3D").click()
    assert picture(page) == before


def test_old_site_prep_link_opens_the_site_view(page, live_server):
    session = designer_session_cookie("site-prep-viewer", staff=True)
    page.context.add_cookies(
        [{"name": "sessionid", "value": session, "url": live_server.url}]
    )
    page.goto(f"{live_server.url}/pos/site-prep/")
    expect(page).to_have_url(re.compile(r"/designer/\?view=site"))
    expect(page.locator("#sitePanel")).to_be_visible()

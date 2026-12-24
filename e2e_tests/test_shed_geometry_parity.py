"""The server and the Designer must read the same sizes from geometry-spec.js.

The building's shape exists only in the browser (geometry.js). The one rule on both
sides is the wall height lookup: the order view needs it without a browser, and the
Designer adds heights saved in that browser.
"""

import pytest
from inventory.shed_geometry import (
    FLOOR_HEIGHT,
    OPENING_SIZES,
    PROFILES,
    wall_heights,
)

DESIGNER = """async (cases) => {
  const base = '/static/shed_designer/';
  const [{ FLOOR_HEIGHT }, { STYLES }, { wallHeights }, { OPENING_TYPES }] = await Promise.all(
    ['geometry.js', 'data.js', 'settings.js', 'openings.js'].map(f => import(base + f)));
  return { floor: FLOOR_HEIGHT,
    walls: cases.map(([style, width, garage]) => { const h = wallHeights(style, garage, width); return [h.front, h.back]; }),
    styles: Object.fromEntries(STYLES.map(s => [s.id, s.profile])),
    openings: Object.fromEntries(Object.entries(OPENING_TYPES).map(([k, o]) => [k, [o.kind, o.w, o.h]])) };
}"""


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
def test_server_and_designer_read_the_same_sizes(page, live_server):
    page.goto(live_server.url + "/designer/")
    cases = [
        [style, width, garage]
        for style in PROFILES
        for width in (6, 8, 10, 12, 14, 20, 24)
        for garage in (False, True)
    ]
    designer = page.evaluate(DESIGNER, cases)
    assert designer["styles"] == PROFILES
    assert designer["floor"] == FLOOR_HEIGHT
    assert {k: tuple(v) for k, v in designer["openings"].items()} == OPENING_SIZES
    for (style, width, garage), walls in zip(cases, designer["walls"]):
        assert tuple(walls) == pytest.approx(
            wall_heights(style, width, has_garage=garage, settings={})
        ), (style, width, garage)

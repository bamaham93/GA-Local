"""The server's shed geometry and the 3D Designer must describe the same building.

Both read their numbers from geometry-spec.js. The formulas that turn those numbers
into a building exist in Python and JavaScript. This compares both, and the drawn
model, for every style and width.
"""

import pytest
from inventory.shed_geometry import (
    FLOOR_HEIGHT,
    OPENING_SIZES,
    PROFILES,
    geometry_from_config,
    roof_profile,
    wall_heights,
)

DESIGNER = """async (cases) => {
  const base = '/static/shed_designer/';
  const [{ buildShed }, { roofProfile, shedGeometry }, { STYLES }, { wallHeights }, { OPENING_TYPES }, THREE] =
    await Promise.all(['shed.js', 'geometry.js', 'data.js', 'settings.js', 'openings.js',
      'vendor/three.module.min.js'].map(f => import(base + f)));
  const colors = Object.fromEntries(
    ['siding', 'trim', 'roof', 'door', 'shutter'].map(k => [k, '#888888']));
  const models = cases.map(c => {
    const garage = Object.values(c.walls).flat().some(o => o.type === 'garage');
    const h = wallHeights(c.style, garage, c.width), r = (c.wallRaise || 0) / 12;
    const front = h.front + r, back = h.back + r;
    const profile = STYLES.find(s => s.id === c.style).profile;
    const model = buildShed({ ...c, style: profile, wallFront: front, wallBack: back,
      colors, siding: 'panel', roof: 'metal', vents: c.vents || {} });
    const size = new THREE.Box3().setFromObject(model);
    const shape = shedGeometry({ ...c, style: profile, wallFront: front, wallBack: back }).roof;
    return { front, back, ridge: shape.hip && shape.hip.ridgeY,
      eaves: shape.hip ? null : [shape.slopes.at(-1).to, shape.slopes[0].from],
      profile: roofProfile(profile, c.width, back, front),
      box: [size.max.x - size.min.x, size.max.z - size.min.z, size.max.y] };
  });
  return { models,
    styles: Object.fromEntries(STYLES.map(s => [s.id, s.profile])),
    openings: Object.fromEntries(Object.entries(OPENING_TYPES).map(([k, o]) => [k, [o.kind, o.w, o.h]])) };
}"""


def _cases():
    empty = {"front": [], "back": [], "left": [], "right": []}
    for style in PROFILES:
        for width in (20, 24) if style == "double-wide-garage" else (8, 10, 12):
            base = {"style": style, "width": width, "length": 20, "walls": empty}
            yield base
            yield {**base, "wallRaise": 12, "vents": {"ridge": True, "cupola": "large"}}
    garage = {**empty, "left": [{"type": "garage", "x": 0}]}
    for style in ("a-frame", "a-frame-garage", "classic-garage"):
        yield {"style": style, "width": 12, "length": 24, "walls": garage}
    yield {
        "style": "classic",
        "width": 12,
        "length": 20,
        "walls": empty,
        "porch": True,
    }


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
def test_server_geometry_matches_the_designer(page, live_server):
    page.goto(live_server.url + "/designer/")
    cases = list(_cases())
    designer = page.evaluate(DESIGNER, cases)

    assert designer["styles"] == PROFILES
    assert set(designer["openings"]) == set(OPENING_SIZES)
    for key, size in designer["openings"].items():
        assert OPENING_SIZES[key] == (size[0], *map(pytest.approx, size[1:])), key

    problems = []
    for case, model in zip(cases, designer["models"]):
        name = f"{case['style']} {case['width']} {sorted(set(case) - {'walls'})}"
        garage = bool(case["walls"]["left"])
        front, back = wall_heights(
            case["style"],
            case["width"],
            has_garage=garage,
            wall_raise_inches=case.get("wallRaise", 0),
            settings={},
        )
        assert (front, back) == pytest.approx((model["front"], model["back"])), name
        shape = roof_profile(PROFILES[case["style"]], case["width"], back, front)
        assert [list(p) for p in shape] == [pytest.approx(p) for p in model["profile"]]
        geometry = geometry_from_config(case)
        roof = geometry.roof
        if model["eaves"]:
            (front_z, front_y), (back_z, back_y) = model["eaves"]
            half = case["width"] / 2
            assert roof["overhang"]["front"] == pytest.approx(front_z - half), name
            assert roof["overhang"]["back"] == pytest.approx(-half - back_z), name
            assert roof["eave_underside"]["front"] == pytest.approx(front_y), name
            assert roof["eave_underside"]["back"] == pytest.approx(back_y), name
        else:
            assert roof["ridges"][0]["height"] == pytest.approx(model["ridge"]), name
        bounds = {name: item.value for name, item in geometry.bounds.items()}
        # The Designer draws a cupola in place; the shipping height leaves it out.
        tops = [item["top"] for item in geometry.protrusions if item.get("top")]
        bounds["height"] = max(bounds["height"], *tops, 0)
        for label, drawn in zip(("length", "width", "height"), model["box"]):
            # Decorative caps, ridge trim and hip-cap ends are left out on purpose.
            difference = bounds[label] - drawn
            if not abs(difference) <= 0.12:
                problems.append((name, label, round(difference, 3)))
    assert not problems
    assert FLOOR_HEIGHT == pytest.approx(8.625 / 12)

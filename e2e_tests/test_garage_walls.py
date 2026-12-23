"""Garage wall defaults, and what still fits on the lower Classic Garage."""

import pytest

CHECK = """async () => {
  const base = '/static/shed_designer/';
  const [{ wallHeights }, { placementProblem }, { defaultWalls }] = await Promise.all(
    ['settings.js', 'import-placement.js', 'openings.js'].map(f => import(base + f)));
  const inches = (...args) => Math.round(wallHeights(...args).front * 12);
  const problems = {};
  for (const style of ['classic-garage', 'a-frame-garage'])
    for (const trimLevel of ['signature', 'newengland']) {
      const walls = defaultWalls(24, 12, true);
      const problem = [];
      for (const [wall, list] of Object.entries(walls)) list.forEach((o, i) => {
        const text = placementProblem({ style, width: 12, length: 24, trimLevel, walls }, wall, o, i);
        if (text) problem.push(`${wall} ${o.type}: ${text}`);
      });
      problems[`${style} ${trimLevel}`] = problem;
    }
  const empty = { front: [], back: [], left: [], right: [] };
  return {
    walls: Object.fromEntries(['a-frame-garage', 'cape-cod-garage', 'dutch-barn-garage',
      'classic-garage', 'double-wide-garage'].map(s => [s, [inches(s, false, 12), inches(s, true, 12)]])),
    shedWithGarageDoor: inches('classic', true, 12),
    problems,
    longWall: placementProblem({ style: 'classic-garage', width: 12, length: 24, trimLevel: 'signature',
      walls: empty }, 'front', { type: 'garage', x: 0 }),
  };
}"""


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
def test_garage_walls_and_default_openings_fit(page, live_server):
    page.goto(live_server.url + "/designer/")
    result = page.evaluate(CHECK)
    assert result["walls"] == {
        "a-frame-garage": [88, 88],
        "cape-cod-garage": [88, 88],
        "dutch-barn-garage": [88, 88],
        "classic-garage": [76, 76],
        "double-wide-garage": [88, 88],
    }
    assert result["shedWithGarageDoor"] == 88
    assert not any(result["problems"].values()), result["problems"]
    # A garage door cannot go in the low side wall.
    assert "too tall" in result["longWall"]

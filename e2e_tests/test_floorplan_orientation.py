"""The printed buildsheet floorplan must match the Designer's own Top View."""

from types import SimpleNamespace

import pytest
from inventory.buildsheet_floorplan import floorplan_geometry
from inventory.designer_layout import to_legacy

LENGTH, WIDTH = 16, 10
PLAN_POSITION = """async ([wall, offset, L, W]) => {
  const { buildPlan } = await import('/static/shed_designer/plan.js');
  const THREE = await import('/static/shed_designer/vendor/three.module.min.js');
  const plan = buildPlan({
    length: L, width: W, walls: { [wall]: [{ type: 'win18x27', x: offset }] },
  });
  plan.updateMatrixWorld(true);
  const symbol = plan.getObjectByName('plan-window');
  const p = symbol.children[0].getWorldPosition(new THREE.Vector3());
  return [p.x + L / 2, W / 2 - p.z];  // feet from left gable, feet from front
}"""


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    "wall,offset", [("front", 5), ("back", 5), ("left", 3), ("right", -3)]
)
def test_buildsheet_and_designer_agree_on_off_center_positions(
    page, live_server, wall, offset
):
    page.goto(live_server.url + "/designer/")
    designer = page.evaluate(PLAN_POSITION, [wall, offset, LENGTH, WIDTH])

    option = SimpleNamespace(
        name="18x27 window",
        code="SOW1827",
        floorplan_width_ft=None,
        floorplan_depth_ft=None,
    )
    placement = SimpleNamespace(
        option_assignment=SimpleNamespace(option=option),
        **to_legacy(wall, offset, WIDTH, LENGTH),
    )
    shed = SimpleNamespace(
        width=WIDTH,
        length=LENGTH,
        floorplan_placements=SimpleNamespace(
            select_related=lambda *args: SimpleNamespace(all=lambda: [placement])
        ),
    )
    printed = floorplan_geometry(shed)[2][0]
    assert printed[0] == wall
    assert printed[1:3] == pytest.approx(tuple(designer), abs=1e-6)

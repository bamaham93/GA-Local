import json
import shutil
import subprocess
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

STATIC = Path(__file__).resolve().parent.parent / "static" / "designer"


class DesignerViewTests(TestCase):
    def test_visitor_can_open_page_and_sees_name_email_gate(self):
        resp = self.client.get(reverse("designer"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'name="lead-name"')
        self.assertContains(resp, 'name="lead-email"')
        self.assertNotContains(resp, 'id="welcome" hidden')
        self.assertFalse(resp.context["designer_config"]["staff"])

    def test_staff_start_without_gate(self):
        user = get_user_model().objects.create_user("sales", password="pw")
        self.client.force_login(user)
        resp = self.client.get(reverse("designer"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'id="welcome" hidden')
        self.assertTrue(resp.context["designer_config"]["staff"])

    def test_marietta_branding_not_pennsylvania(self):
        resp = self.client.get(reverse("designer"))
        self.assertContains(resp, "Marietta, GA")
        self.assertNotContains(resp, "610")
        self.assertNotContains(resp, "sheds@greenacres.info")

    def test_no_price_wording(self):
        resp = self.client.get(reverse("designer"))
        self.assertNotContains(resp, "$")


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_model_and_design_round_trip():
    script = f"""
    import {{ designToModel, modelToDesign }} from '{(STATIC / "blueprints.js").as_posix()}';
    const d = {{ kind: 'shed', style: 'gable', width: 10, length: 16, notes: 'call back',
      walls: {{ front: [{{ type: 'double', x: 0.9 }}], back: [], left: [], right: [] }} }};
    const m = designToModel(d, ' Standard 10x16 ');
    const back = modelToDesign(m);
    console.log(JSON.stringify({{ name: m.name, hasNotes: 'notes' in m.base, back }}));
    """
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    result = json.loads(out)
    assert result["name"] == "Standard 10x16"
    assert result["hasNotes"] is False
    assert result["back"]["walls"]["front"] == [{"type": "double", "x": 0.9}]
    assert result["back"]["kind"] == "shed"


def _node(script):
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return json.loads(out)


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_dormer_matches_lantz_drawing():
    """Five windows -> 12 ft dormer; windows sit on a 27 in. pitch (Classic 10x20 drawing)."""
    res = _node(
        f"""
    import {{ dormerSpec, fits, OPENING_TYPES }} from '{(STATIC / "openings.js").as_posix()}';
    const spec = dormerSpec(5);
    const door = {{ type: 'door3', x: 8 }};
    const list = [door];
    let allFit = true;
    for (const x of spec.xs) {{
      const w = {{ type: 'window', x }};
      if (!fits(list, w, 20, false)) allFit = false;
      list.push(w);
    }}
    const tooMany = dormerSpec(7);
    const sevenFit = tooMany.xs.every((x) => fits([door], {{ type: 'window', x }}, 20, false));
    console.log(JSON.stringify({{ width: spec.width, xs: spec.xs, allFit, sevenFit, door: OPENING_TYPES.door3 }}));
    """
    )
    assert res["width"] == 12
    assert res["xs"] == [-4.5, -2.25, 0, 2.25, 4.5]
    assert res["allFit"] is True
    assert res["sevenFit"] is False
    assert res["door"]["w"] == 3


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_lantz_roof_pitches():
    """Classic 9/12, Cape Cod 6.5/12, A-Frame 5/12 on a 10 ft wide shed (5 ft half-span)."""
    res = _node(
        f"""
    import {{ CATEGORIES }} from '{(STATIC / "data.js").as_posix()}';
    const styles = Object.fromEntries(CATEGORIES.flatMap((c) => c.styles).map((s) => [s.id, s.pitch]));
    console.log(JSON.stringify(styles));
    """
    )
    assert res == {"classic": 9, "cape-cod": 6.5, "a-frame": 5}


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_actual_width_and_default_wall_height():
    res = _node(
        f"""
    import {{ actualWidth, defaultWallHeight }} from '{(STATIC / "data.js").as_posix()}';
    console.log(JSON.stringify({{
      w12: actualWidth(12), w6: actualWidth(6), w10: actualWidth(10), w14: actualWidth(14),
      classic12: defaultWallHeight('classic', 12), classic10: defaultWallHeight('classic', 10),
      cape12: defaultWallHeight('cape-cod', 12),
    }}));
    """
    )
    assert res["w12"] == 11.5
    assert res["w6"] == pytest.approx(71 / 12)
    assert res["w10"] == pytest.approx(117.5 / 12)
    assert res["w14"] == pytest.approx(161 / 12)
    assert res["classic12"] == 5.75
    assert res["classic10"] == res["cape12"] == pytest.approx(76 / 12)

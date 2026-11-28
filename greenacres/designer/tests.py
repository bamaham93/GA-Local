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

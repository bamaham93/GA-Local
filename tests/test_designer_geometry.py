"""Exercise the real Three.js geometry and texture instructions without WebGL."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from inventory.shed_height_reference import CATALOG_PEAKS


def run_node(script, *args):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required for designer geometry checks")
    result = subprocess.run(
        [node, str(Path(__file__).parent / "js" / script), *args],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.ultra_fast
def test_designer_geometry_and_shared_palette():
    run_node("designer_geometry.mjs")


@pytest.mark.ultra_fast
def test_shed_geometry_matches_known_sizes_and_the_drawn_model():
    # The barn roof shapes come from the catalog. Other styles follow Lantz.
    peaks = {
        "dutch-barn": CATALOG_PEAKS["DBarn"],
        "mini-barn": CATALOG_PEAKS["MBarn"],
    }
    run_node("shed_geometry.mjs", json.dumps(peaks))


@pytest.mark.ultra_fast
def test_clamp_suggestions_follow_the_draft_policy():
    run_node("clamp_rules.mjs")


@pytest.mark.ultra_fast
def test_spacing_between_neighbors():
    run_node("spacing_rules.mjs")

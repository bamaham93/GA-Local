"""Run the actual placement planner with repeated features and corner conflicts."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.ultra_fast
def test_designer_import_placement():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required for Designer placement checks")
    result = subprocess.run(
        [node, str(Path(__file__).parent / "js" / "designer_import.mjs")],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.ultra_fast
def test_designer_exact_opening_clearances():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required for Designer placement checks")
    result = subprocess.run(
        [node, str(Path(__file__).parent / "js" / "designer_opening_clearances.mjs")],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.ultra_fast
@pytest.mark.parametrize(
    "fixture_name", ["designer_ls254169.json", "designer_quaker_10x10.json"]
)
def test_server_protects_nominal_opening_envelopes(fixture_name):
    from inventory.designer_create import _validate_config

    fixture = json.loads(
        (Path(__file__).parent / "fixtures" / fixture_name).read_text()
    )
    config = fixture["configuration"]
    config["tightFitWalls"] = ["front"]
    _validate_config(config)
    for x, message in [(2.9, "overlap"), (4.3, "within"), (float("nan"), "finite")]:
        config["walls"]["front"][-1]["x"] = x
        with pytest.raises(ValueError, match=message):
            _validate_config(config)

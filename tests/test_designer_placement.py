"""Run the actual placement planner with repeated features and corner conflicts."""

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

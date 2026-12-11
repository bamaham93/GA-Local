"""Exercise the real Three.js geometry and texture instructions without WebGL."""

import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.ultra_fast
def test_designer_geometry_and_shared_palette():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required for designer geometry checks")
    result = subprocess.run(
        [node, str(Path(__file__).parent / "js" / "designer_geometry.mjs")],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr

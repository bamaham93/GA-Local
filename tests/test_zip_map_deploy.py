"""Exercise the actual deployment helper without installing system packages."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "deploy" / "check-zip-map.sh"


@pytest.mark.fast
@pytest.mark.skipif(os.name != "posix" or not shutil.which("bash"), reason="needs bash")
@pytest.mark.parametrize(
    "native,apt,check", [(0, 0, 0), (1, 0, 0), (1, 1, 0), (1, 1, 1)]
)
def test_map_deployment(tmp_path, native, apt, check):
    for name, body in {
        "python": """
if [ "$1" = "-c" ]; then exit "$NATIVE"; fi
echo "$*" >> calls
exit "$CHECK"
""",
        "sudo": 'echo "$*" >> calls; exit "$APT"',
        "apt-get": "exit 99",
    }.items():
        path = tmp_path / name
        path.write_text("#!/bin/sh\n" + body)
        path.chmod(0o755)
    result = subprocess.run(
        ["bash", str(SCRIPT), str(tmp_path / "python")],
        cwd=tmp_path,
        env=dict(
            os.environ,
            PATH=f"{tmp_path}:{os.environ['PATH']}",
            NATIVE=str(native),
            APT=str(apt),
            CHECK=str(check),
        ),
    )
    calls = (tmp_path / "calls").read_text().splitlines()
    assert calls[-1] == "manage.py check_zip_map"
    assert ("-n apt-get update" in calls) == bool(native)
    assert any("libgeos-dev libgdal-dev" in line for line in calls) == bool(
        native and not apt
    )
    assert result.returncode == check

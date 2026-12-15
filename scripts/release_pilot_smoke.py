"""Check a verified revision with no live checkout, settings file or database."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    sha = os.environ.get("PILOT_SHA", "")
    if not re.fullmatch("[0-9a-f]{40}", sha):
        raise SystemExit("Pass the exact verified commit as PILOT_SHA")
    actual = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
    ).strip()
    if actual != sha:
        raise SystemExit("Pilot checkout does not match the verified commit")
    if sys.version_info[:2] != (3, 14):
        raise SystemExit("The pilot runner must use Python 3.14")

    # Only process/OS settings needed by Python and pip. Do not load an env file
    # or inherit CrossCut credentials or production integration settings.
    env_keys = {
        "PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "HOME",
        "USERPROFILE", "LOCALAPPDATA", "APPDATA", "LANG", "LC_ALL",
    }
    env = {k: v for k, v in os.environ.items() if k.upper() in env_keys}
    with tempfile.TemporaryDirectory(prefix="crosscut-release-pilot-") as work:
        workdir = Path(work)
        (workdir / "temp").mkdir()
        env.update(
            TMP=str(workdir / "temp"),
            TEMP=str(workdir / "temp"),
            TMPDIR=str(workdir / "temp"),
            PIP_CONFIG_FILE=os.devnull,
            PYTHONPATH=os.pathsep.join([str(workdir), str(ROOT / "greenacres")]),
            DJANGO_SETTINGS_MODULE="pilot_settings",
            DJANGO_DEBUG="false",
            DJANGO_SECRET_KEY="throwaway-crosscut-release-pilot-key",
        )
        (workdir / "pilot_settings.py").write_text(
            "from greenacres.settings import *\n"
            "DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', "
            f"'NAME': {str(workdir / 'pilot.sqlite3')!r}}}}}\n"
            f"STATIC_ROOT = {str(workdir / 'static')!r}\n"
            f"MEDIA_ROOT = {str(workdir / 'media')!r}\n"
            "EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'\n"
            "ALLOWED_HOSTS = ['localhost']\n",
            encoding="utf-8",
        )
        venv.EnvBuilder(with_pip=True).create(workdir / "venv")
        executable = workdir / "venv" / (
            "Scripts/python.exe" if os.name == "nt" else "bin/python"
        )

        def run(*args: str) -> None:
            subprocess.run(
                [str(executable), *args], cwd=workdir, env=env, check=True
            )

        run("-m", "pip", "install", "-r", str(ROOT / "requirements.txt"))
        run("-m", "django", "migrate", "--noinput")
        run("-m", "django", "collectstatic", "--noinput")
        run("-m", "django", "check")
        run(
            "-c",
            "import django; django.setup(); from django.test import Client; "
            "r = Client(HTTP_HOST='localhost').get('/api/health/'); "
            "assert r.status_code == 200, r.status_code; "
            "assert r.json().get('status') == 'ok', r.json()",
        )
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as output:
            output.write(f"Smoke check passed for `{sha}`.\n\n")
            output.write(f"Verified CI: {os.environ.get('PILOT_CI_URL', '')}\n")


if __name__ == "__main__":
    main()

"""Front-end libraries are served by CrossCut, so pages work without internet."""

import re
from pathlib import Path

import pytest
from api.pwa_views import PRECACHED_LIBRARIES
from django.contrib.staticfiles import finders
from django.urls import reverse

APP = Path(__file__).resolve().parents[1] / "greenacres"
CDN = re.compile(r"cdn\.jsdelivr\.net|unpkg\.com|cdnjs\.cloudflare\.com")
VENDOR_LINK = re.compile(r"""{% static ['"](vendor/[^'"]+)['"] %}""")
TEMPLATES = sorted(
    path for path in (APP / "templates").rglob("*") if path.suffix in {".html", ".js"}
)

pytestmark = pytest.mark.fast


def test_no_page_loads_a_library_from_a_cdn():
    scripts = [
        path
        for path in (APP / "static").rglob("*")
        if path.suffix in {".js", ".css"}
        and "vendor" not in path.parts
        and not path.name.endswith((".min.js", ".min.css"))
    ]
    assert TEMPLATES and scripts
    offenders = [
        str(path.relative_to(APP))
        for path in TEMPLATES + scripts
        if CDN.search(path.read_text(encoding="utf-8"))
    ]
    assert offenders == []


def test_every_linked_library_file_exists():
    linked = {
        name
        for path in TEMPLATES
        for name in VENDOR_LINK.findall(path.read_text(encoding="utf-8"))
    }
    assert linked
    missing = [
        name for name in linked | set(PRECACHED_LIBRARIES) if not finders.find(name)
    ]
    assert missing == []


def test_offline_cache_uses_the_same_files_as_the_base_page(admin_client):
    base = (APP / "templates" / "base.html").read_text(encoding="utf-8")
    assert set(VENDOR_LINK.findall(base)) == set(PRECACHED_LIBRARIES)
    worker = admin_client.get(reverse("service-worker")).content.decode()
    for name in PRECACHED_LIBRARIES:
        assert f"'/static/{name}'" in worker

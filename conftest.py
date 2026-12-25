"""Global pytest collection guards for constrained environments.

These guards only skip dependency-bound test modules when key optional
runtime packages are unavailable in the active Python environment.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from urllib.parse import urlsplit

import pytest


def _has_module(module_name: str) -> bool:
    return importlib.util.find_spec(module_name) is not None


def pytest_ignore_collect(
    collection_path: Path, config
) -> bool:  # pragma: no cover - pytest hook
    parts = collection_path.parts
    name = collection_path.name

    has_django = _has_module("django")
    has_playwright = _has_module("playwright")

    # Django app tests require Django + pytest-django stack.
    if (
        "greenacres" in parts
        and ("tests" in parts or name == "tests.py")
        and not has_django
    ):
        return True

    # Browser e2e tests require Playwright.
    if (
        "e2e_tests" in parts
        and name in {"test_smoke.py", "test_navigation.py", "test_authentication.py"}
        and not has_playwright
    ):
        return True

    # Django setup e2e test requires Django.
    if "e2e_tests" in parts and name == "test_django_setup.py" and not has_django:
        return True

    return False


def pytest_collection_modifyitems(items) -> None:
    """Classify un-tiered non-browser tests as slow integration coverage."""
    for item in items:
        if item.get_closest_marker("e2e"):
            continue
        if any(
            item.get_closest_marker(marker) for marker in ("ultra_fast", "fast", "slow")
        ):
            continue
        item.add_marker(pytest.mark.slow)


@pytest.fixture(autouse=True)
def _no_live_http(monkeypatch):
    """Tests must never reach a real service, such as the live ntfy server.

    Code under test sees an ordinary connection error. Tests that need a reply
    patch ``requests`` themselves, which replaces this guard for that test.
    """
    if not _has_module("requests"):
        return
    import requests

    original = requests.sessions.Session.request

    def guarded(self, method, url, *args, **kwargs):
        if urlsplit(str(url)).hostname in {"localhost", "127.0.0.1", "::1"}:
            return original(self, method, url, *args, **kwargs)
        raise requests.exceptions.ConnectionError(
            f"Blocked a live request to {urlsplit(str(url)).hostname} during tests."
        )

    monkeypatch.setattr(requests.sessions.Session, "request", guarded)


@pytest.fixture(autouse=True)
def _order_packets_in_tmp(tmp_path_factory, monkeypatch):
    """Released packets are files. Tests must not write into the app folder."""
    folder = tmp_path_factory.mktemp("order_packets")
    monkeypatch.setenv("ORDER_PACKET_DIR", str(folder))
    from django.conf import settings

    if settings.configured:
        monkeypatch.setattr(settings, "ORDER_PACKET_DIR", str(folder), raising=False)

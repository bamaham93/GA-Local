"""Global pytest collection guards for constrained environments.

These guards only skip dependency-bound test modules when key optional
runtime packages are unavailable in the active Python environment.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path


def _has_module(module_name: str) -> bool:
    return importlib.util.find_spec(module_name) is not None


def pytest_ignore_collect(collection_path: Path, config) -> bool:  # pragma: no cover - pytest hook
    path_str = str(collection_path)

    has_django = _has_module("django")
    has_playwright = _has_module("playwright")

    # Django app tests require Django + pytest-django stack.
    if "greenacres" in path_str and "/tests/" in path_str and not has_django:
        return True

    # Browser e2e tests require Playwright.
    if "e2e_tests" in path_str and path_str.endswith((
        "test_smoke.py",
        "test_navigation.py",
        "test_authentication.py",
    )) and not has_playwright:
        return True

    # Django setup e2e test requires Django.
    if path_str.endswith("e2e_tests/test_django_setup.py") and not has_django:
        return True

    return False

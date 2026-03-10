"""
Pytest configuration for E2E tests.

Provides fixtures and setup for Playwright-based end-to-end tests.
"""
import importlib.util

import pytest

# Mark all tests in this directory as requiring the transactional database
# This is required for live_server fixture
pytestmark = [pytest.mark.django_db(transaction=True)]


def _playwright_available() -> bool:
    """Return True if the Playwright sync API can be imported."""
    return importlib.util.find_spec("playwright") is not None


def pytest_collection_modifyitems(config, items):
    """Skip e2e tests automatically when Playwright is unavailable."""
    if _playwright_available():
        return

    skip_playwright = pytest.mark.skip(reason="Playwright is required for e2e tests")
    for item in items:
        if item.get_closest_marker("e2e") is not None:
            item.add_marker(skip_playwright)


@pytest.fixture(scope="function")
def test_user():
    """Create a test user for authentication tests."""
    from django.contrib.auth import get_user_model

    User = get_user_model()
    user = User.objects.create_user(
        username="testuser",
        password="testpass123",
        email="test@example.com"
    )
    return user


@pytest.fixture(scope="function")
def live_server_url(live_server):
    """
    Use Django's built-in live_server fixture and return its URL.
    """
    return live_server.url


@pytest.fixture(scope="function")
def browser():
    """Provide a Playwright browser instance."""
    playwright = pytest.importorskip(
        "playwright.sync_api",
        reason="Playwright is required for e2e tests",
    )

    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        yield browser
        browser.close()


@pytest.fixture(scope="function")
def page(browser):
    """Provide a Playwright page instance."""
    page = browser.new_page()
    yield page
    page.screenshot(path="/tmp/test_final.png")  # Always capture final state
    page.close()

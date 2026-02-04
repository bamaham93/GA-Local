"""
Pytest configuration for E2E tests.

Provides fixtures and setup for Playwright-based end-to-end tests.
"""
import pytest
from playwright.sync_api import sync_playwright

# Mark all tests in this directory as requiring the transactional database
# This is required for live_server fixture
pytestmark = [pytest.mark.django_db(transaction=True)]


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
    with sync_playwright() as p:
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


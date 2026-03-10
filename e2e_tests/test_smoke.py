"""
Basic E2E smoke tests to verify critical pages load correctly.
"""
import pytest

playwright = pytest.importorskip("playwright.sync_api", reason="Playwright is required for e2e tests")
expect = playwright.expect
Page = playwright.Page


@pytest.mark.e2e
def test_home_page_loads(page: Page, live_server_url: str):
    """Test that the home page loads successfully."""
    page.goto(live_server_url)
    
    # The home page may redirect to login - either is acceptable
    # Just check that the page loaded successfully
    assert page.url.startswith(live_server_url)
    
    # Take a screenshot for verification
    page.screenshot(path="/tmp/home_page.png")


@pytest.mark.e2e
def test_home_page_title_check(page: Page, live_server_url: str):
    """Test that pages have proper HTML structure."""
    page.goto(live_server_url)
    
    # Check for basic HTML elements (title tag exists)
    expect(page.locator('title')).not_to_be_empty()


@pytest.mark.e2e
def test_admin_login_page_loads(page: Page, live_server_url: str):
    """Test that the admin login page is accessible."""
    page.goto(f"{live_server_url}/admin/")
    
    # Should redirect to login or show login form
    expect(page.locator('input[name="username"]')).to_be_visible(timeout=5000)
    expect(page.locator('input[name="password"]')).to_be_visible(timeout=5000)
    
    page.screenshot(path="/tmp/admin_login.png")

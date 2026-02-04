"""
Basic E2E smoke tests to verify critical pages load correctly.
"""
import pytest
from playwright.sync_api import Page, expect


@pytest.mark.e2e
def test_home_page_loads(page: Page, live_server_url: str):
    """Test that the home page loads successfully."""
    page.goto(live_server_url)
    
    # Check that the page loads (status should be 200 or redirects to login)
    # The page should have content indicating it loaded
    expect(page).to_have_url(f"{live_server_url}/", timeout=5000)
    
    # Take a screenshot for verification
    page.screenshot(path="/tmp/home_page.png")


@pytest.mark.e2e
def test_home_page_has_title(page: Page, live_server_url: str):
    """Test that the home page has a proper title."""
    page.goto(live_server_url)
    
    # Check for a title (adjust based on actual application title)
    expect(page).to_have_title("Green Acres", timeout=5000)


@pytest.mark.e2e
def test_admin_login_page_loads(page: Page, live_server_url: str):
    """Test that the admin login page is accessible."""
    page.goto(f"{live_server_url}/admin/")
    
    # Should redirect to login or show login form
    expect(page.locator('input[name="username"]')).to_be_visible(timeout=5000)
    expect(page.locator('input[name="password"]')).to_be_visible(timeout=5000)
    
    page.screenshot(path="/tmp/admin_login.png")

"""
E2E tests for navigation between main application sections.
"""
import pytest
from playwright.sync_api import Page, expect


@pytest.mark.e2e
def test_navigation_to_webtools(page: Page, live_server_url: str, test_user):
    """Test navigation to webtools section."""
    # Login first
    page.goto(f"{live_server_url}/accounts/login/")
    page.fill('input[name="username"]', "testuser")
    page.fill('input[name="password"]', "testpass123")
    page.click('button[type="submit"], input[type="submit"]')
    page.wait_for_url(f"{live_server_url}/**", timeout=5000)
    
    # Navigate to webtools
    page.goto(f"{live_server_url}/webtools/")
    
    # Verify page loaded
    expect(page).to_have_url(f"{live_server_url}/webtools/", timeout=5000)
    page.screenshot(path="/tmp/webtools_page.png")


@pytest.mark.e2e
def test_navigation_to_inventory(page: Page, live_server_url: str, test_user):
    """Test navigation to inventory section."""
    # Login first
    page.goto(f"{live_server_url}/accounts/login/")
    page.fill('input[name="username"]', "testuser")
    page.fill('input[name="password"]', "testpass123")
    page.click('button[type="submit"], input[type="submit"]')
    page.wait_for_url(f"{live_server_url}/**", timeout=5000)
    
    # Navigate to inventory
    page.goto(f"{live_server_url}/inventory/")
    
    # Verify page loaded (check URL or page content)
    expect(page).to_have_url(f"{live_server_url}/inventory/", timeout=5000)
    page.screenshot(path="/tmp/inventory_page.png")


@pytest.mark.e2e
def test_navigation_to_reports(page: Page, live_server_url: str, test_user):
    """Test navigation to reports section."""
    # Login first
    page.goto(f"{live_server_url}/accounts/login/")
    page.fill('input[name="username"]', "testuser")
    page.fill('input[name="password"]', "testpass123")
    page.click('button[type="submit"], input[type="submit"]')
    page.wait_for_url(f"{live_server_url}/**", timeout=5000)
    
    # Navigate to reports
    page.goto(f"{live_server_url}/reports/")
    
    # Verify page loaded
    expect(page).to_have_url(f"{live_server_url}/reports/", timeout=5000)
    page.screenshot(path="/tmp/reports_page.png")

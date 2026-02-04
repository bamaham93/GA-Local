"""
E2E tests for user authentication flows.
"""
import pytest
from playwright.sync_api import Page, expect


@pytest.mark.e2e
def test_login_page_accessible(page: Page, live_server_url: str):
    """Test that the login page is accessible."""
    page.goto(f"{live_server_url}/accounts/login/")
    
    # Check for login form elements
    expect(page.locator('input[name="username"]')).to_be_visible(timeout=5000)
    expect(page.locator('input[name="password"]')).to_be_visible(timeout=5000)
    expect(page.locator('button[type="submit"], input[type="submit"]')).to_be_visible()


@pytest.mark.e2e
def test_login_with_valid_credentials(page: Page, live_server_url: str, test_user):
    """Test logging in with valid credentials."""
    page.goto(f"{live_server_url}/accounts/login/")
    
    # Fill in login form
    page.fill('input[name="username"]', "testuser")
    page.fill('input[name="password"]', "testpass123")
    
    # Submit form
    page.click('button[type="submit"], input[type="submit"]')
    
    # Wait for redirect after successful login
    page.wait_for_url(f"{live_server_url}/**", timeout=5000)
    
    # Should be redirected away from login page
    assert "/accounts/login/" not in page.url
    
    page.screenshot(path="/tmp/logged_in.png")


@pytest.mark.e2e
def test_login_with_invalid_credentials(page: Page, live_server_url: str):
    """Test logging in with invalid credentials shows error."""
    page.goto(f"{live_server_url}/accounts/login/")
    
    # Fill in login form with invalid credentials
    page.fill('input[name="username"]', "invaliduser")
    page.fill('input[name="password"]', "wrongpassword")
    
    # Submit form
    page.click('button[type="submit"], input[type="submit"]')
    
    # Should stay on login page with error message
    expect(page).to_have_url(f"{live_server_url}/accounts/login/", timeout=5000)
    
    # Look for error message (common Django error patterns)
    error_locator = page.locator('.errorlist, .error, [class*="error"]')
    expect(error_locator).to_be_visible(timeout=3000)

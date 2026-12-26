"""
E2E tests for user authentication flows.
"""
import pytest

from .test_designer_import import in_database

playwright = pytest.importorskip("playwright.sync_api", reason="Playwright is required for e2e tests")
expect = playwright.expect
Page = playwright.Page


@pytest.mark.e2e
def test_login_page_accessible(page: Page, live_server_url: str):
    """Test that the login page is accessible."""
    page.goto(f"{live_server_url}/accounts/login/")
    
    # Check for login form elements
    expect(page.locator('input[name="username"]')).to_be_visible(timeout=5000)
    expect(page.locator('input[name="password"]')).to_be_visible(timeout=5000)
    # Check for the Login button specifically (not the Search button)
    expect(page.get_by_role("button", name="Log In")).to_be_visible()


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
def test_login_with_valid_credentials(page: Page, live_server_url: str):
    """Test logging in with valid credentials."""

    def create_user():
        from django.contrib.auth import get_user_model

        get_user_model().objects.create_user("testuser2", password="testpass123")

    in_database(create_user)

    page.goto(f"{live_server_url}/accounts/login/")
    
    # Fill in login form
    page.fill('input[name="username"]', "testuser2")
    page.fill('input[name="password"]', "testpass123")
    
    # Submit form - use the specific Log In button
    page.get_by_role("button", name="Log In").click()
    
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
    page.get_by_role("button", name="Log In").click()
    
    # Should stay on login page (may have query params)
    assert "/accounts/login/" in page.url
    
    # Look for error message (common Django error patterns)
    error_locator = page.locator('.errorlist, .error, [class*="error"], .alert')
    expect(error_locator.first).to_be_visible(timeout=3000)

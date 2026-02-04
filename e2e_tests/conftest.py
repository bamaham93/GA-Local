"""
Pytest configuration for E2E tests.

Provides fixtures and setup for Playwright-based end-to-end tests.
"""
import pytest

# Mark all tests in this directory as requiring the transactional database
# This is required for live_server fixture
pytestmark = [pytest.mark.django_db(transaction=True)]


@pytest.fixture(scope="function")
def test_user(transactional_db):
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


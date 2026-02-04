"""
Pytest configuration for E2E tests.

Provides fixtures and setup for Playwright-based end-to-end tests.
"""
import os
import subprocess
import time

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command

User = get_user_model()


@pytest.fixture(scope="session")
def django_db_setup(django_db_setup, django_db_blocker):
    """Setup test database with migrations."""
    with django_db_blocker.unblock():
        call_command("migrate", "--noinput")


@pytest.fixture(scope="session")
def live_server_url():
    """
    Start a Django development server for E2E tests.
    Returns the URL of the live server.
    """
    # Use a fixed port to avoid conflicts
    port = 8000
    base_url = f"http://127.0.0.1:{port}"
    
    # Start Django development server in background
    process = subprocess.Popen(
        ["python", "greenacres/manage.py", "runserver", f"{port}", "--noreload"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd="/home/runner/work/GA-Local/GA-Local",
    )
    
    # Wait for server to be ready
    max_retries = 30
    for _ in range(max_retries):
        try:
            import requests
            response = requests.get(base_url, timeout=1)
            if response.status_code in [200, 302, 404]:  # Server is responding
                break
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout):
            time.sleep(0.5)
    else:
        process.terminate()
        raise RuntimeError("Django server failed to start")
    
    yield base_url
    
    # Cleanup: stop the server
    process.terminate()
    process.wait(timeout=5)


@pytest.fixture(scope="function")
def test_user(db):
    """Create a test user for authentication tests."""
    user = User.objects.create_user(
        username="testuser",
        password="testpass123",
        email="test@example.com"
    )
    return user

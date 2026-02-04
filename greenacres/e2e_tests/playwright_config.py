"""
Playwright configuration for E2E tests.

This module configures Playwright behavior for end-to-end testing.
"""
from playwright.sync_api import Playwright

# Browser configuration
BROWSER_TYPE = "chromium"  # Can be "chromium", "firefox", or "webkit"
HEADLESS = True  # Run browsers in headless mode by default

# Viewport configuration
VIEWPORT = {"width": 1280, "height": 720}

# Timeouts (in milliseconds)
DEFAULT_TIMEOUT = 30000
NAVIGATION_TIMEOUT = 30000

# Screenshot configuration
SCREENSHOT_ON_FAILURE = True
SCREENSHOT_DIR = "/tmp"


def get_browser_config():
    """Get browser configuration for Playwright."""
    return {
        "headless": HEADLESS,
        "args": [
            "--disable-dev-shm-usage",  # Overcome limited resource problems
            "--disable-blink-features=AutomationControlled",  # Hide automation
        ],
    }


def get_context_config():
    """Get browser context configuration."""
    return {
        "viewport": VIEWPORT,
        "ignore_https_errors": True,  # For local development
    }

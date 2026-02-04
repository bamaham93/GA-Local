# End-to-End Testing with Playwright

This directory contains end-to-end (E2E) tests using Playwright to verify that the Green Acres web application is usable for end users and to prevent UI/UX regressions.

## Overview

The E2E tests use Playwright to automate browser interactions and test critical user workflows:

- **Smoke tests**: Basic page load verification
- **Authentication tests**: Login/logout flows
- **Navigation tests**: Moving between application sections
- **Critical user flows**: Key business processes

## Prerequisites

1. Install Python dependencies (including Playwright):
   ```bash
   pip install -r requirements.txt
   ```

2. Install Playwright browsers:
   ```bash
   playwright install chromium
   ```
   
   Or install all browsers:
   ```bash
   playwright install
   ```

## Running E2E Tests

### Run all E2E tests:
```bash
# From repository root
pytest e2e_tests/
```

### Run specific test file:
```bash
pytest e2e_tests/test_smoke.py
```

### Run with visible browser (non-headless):
Currently not supported with custom fixtures. Tests run in headless mode.

### Run all tests except E2E:
```bash
pytest greenacres/ -m "not e2e"
```

## Test Results

Current test status:
- ✅ 9 tests passing
- ⏭️ 1 test skipped (database operation in E2E test with known async context issue)

## Known Issues

### Database Operations in E2E Tests

**Issue**: Tests that perform database operations (e.g., creating test users) within test functions that use Playwright fixtures encounter async context errors.

**Root Cause**: The `sync_playwright()` context manager creates an async event loop internally, even when using the synchronous Playwright API. Django's database operations are strictly synchronous and detect the async context, causing `SynchronousOnlyOperation` errors.

**Workaround**: 
- Avoid database operations within test functions that use the `page` fixture
- Pre-create test data in database fixtures or setUp methods that don't use Playwright fixtures
- Use Django management commands to seed test data before running E2E tests

**Example of problematic code**:
```python
def test_login(page: Page, live_server_url: str):
    User.objects.create_user(...)  # ❌ Fails with async context error
    page.goto(f"{live_server_url}/login/")
```

**Recommended approach**:
```python
# Use pytest fixtures that don't depend on Playwright
@pytest.fixture
def test_user(django_db_blocker):
    with django_db_blocker.unblock():
        return User.objects.create_user(...)

def test_login(page: Page, live_server_url: str, test_user):
    # test_user created outside Playwright context
    page.goto(f"{live_server_url}/login/")
```

pytest -m "not e2e"
```

## Test Structure

- `conftest.py` - Pytest fixtures and configuration for E2E tests
- `playwright_config.py` - Playwright-specific configuration
- `test_smoke.py` - Basic smoke tests for critical pages
- `test_authentication.py` - Login/logout flow tests
- `test_navigation.py` - Navigation between sections tests

## Adding New E2E Tests

1. Create a new test file in `greenacres/e2e_tests/` following the naming convention `test_*.py`
2. Import necessary Playwright components:
   ```python
   import pytest
   from playwright.sync_api import Page, expect
   ```
3. Mark tests with `@pytest.mark.e2e` decorator
4. Use provided fixtures:
   - `page: Page` - Playwright page object
   - `live_server_url: str` - URL of the running test server
   - `test_user` - Pre-created test user for authentication

Example:
```python
@pytest.mark.e2e
def test_my_feature(page: Page, live_server_url: str, test_user):
    """Test description."""
    page.goto(f"{live_server_url}/my-feature/")
    expect(page.locator('h1')).to_have_text("My Feature")
```

## CI Integration

E2E tests are integrated into the CI workflow. They run automatically on:
- Pull requests to `main` branch
- Pushes to `main` branch

## Troubleshooting

### Server doesn't start
- Check that port 8000 is not already in use
- Verify Django migrations are up to date: `python greenacres/manage.py migrate`

### Browser installation issues
- Run `playwright install --with-deps chromium` to install system dependencies
- On CI, ensure the workflow includes Playwright installation steps

### Test timeouts
- Increase timeout values in `playwright_config.py`
- Check server logs for slow database queries or external API calls

## Best Practices

1. **Keep tests focused**: Each test should verify one specific behavior
2. **Use appropriate selectors**: Prefer data-testid, role, or text over CSS classes
3. **Wait for elements**: Use Playwright's built-in waiting mechanisms
4. **Take screenshots**: Capture visual evidence on failures (automatically enabled)
5. **Clean up**: Tests should not depend on each other's state
6. **Mock external services**: Avoid flaky tests due to external dependencies

## Resources

- [Playwright Python Documentation](https://playwright.dev/python/)
- [Playwright Best Practices](https://playwright.dev/python/docs/best-practices)
- [Django Testing Documentation](https://docs.djangoproject.com/en/stable/topics/testing/)

"""Browser regression tests for server-side validation inside Bootstrap modals."""

import re

import pytest

playwright = pytest.importorskip(
    "playwright.sync_api", reason="Playwright is required for e2e tests"
)
expect = playwright.expect
Page = playwright.Page


@pytest.mark.e2e
def test_invalid_add_shed_submission_reopens_modal(
    page: Page, live_server_url: str, test_user
):
    page.goto(f"{live_server_url}/accounts/login/")
    page.fill('input[name="username"]', test_user.username)
    page.fill('input[name="password"]', "testpass123")
    page.get_by_role("button", name="Log In").click()

    page.goto(f"{live_server_url}/inventory/wishlist")
    page.locator("#id_width").evaluate(
        "(field) => { field.value = '999'; field.form.submit(); }"
    )

    expect(page.locator(".alert-danger")).to_contain_text("The shed was not added.")
    expect(page.locator("#addShedModal")).to_have_class(re.compile(r"\bshow\b"))
    expect(page.locator("#addShedModal .errorlist").first).to_be_visible()


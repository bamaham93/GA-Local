"""Browser regression tests for server-side validation inside Bootstrap modals."""

import re

import pytest

playwright = pytest.importorskip(
    "playwright.sync_api", reason="Playwright is required for e2e tests"
)
expect = playwright.expect
Page = playwright.Page


@pytest.mark.e2e
def test_server_validation_error_reopens_its_modal(page: Page, live_server_url: str):
    page.add_init_script(
        """
        document.addEventListener('DOMContentLoaded', function () {
          const modal = document.createElement('div');
          modal.id = 'validation-test-modal';
          modal.className = 'modal fade';
          modal.innerHTML = '<div class="modal-dialog"><div class="modal-content">' +
            '<ul class="errorlist"><li>Correct the test field.</li></ul>' +
            '</div></div>';
          document.body.appendChild(modal);
        });
        """
    )
    page.goto(f"{live_server_url}/accounts/login/")

    expect(page.locator("#validation-test-modal")).to_have_class(
        re.compile(r"\bshow\b")
    )
    expect(page.locator("#validation-test-modal .errorlist")).to_be_visible()

warning: in the working copy of 'e2e_tests/test_modal_validation.py', LF will be replaced by CRLF the next time Git touches it

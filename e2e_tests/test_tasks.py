"""Task workflow through the existing CrossCut Web Tools navigation."""

import pytest
from playwright.sync_api import expect

from .test_designer_import import in_database

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def test_task_followup_workflow(page, live_server_url):
    def seed():
        from django.contrib.auth.models import Group, User
        from stores.models import Store

        store = Store.objects.create(name="Task Browser", code="task-browser")
        user = User.objects.create_user("task-browser", password="local-test-only")
        user.groups.add(Group.objects.create(name="Store: Task Browser"))
        return store.pk

    in_database(seed)
    page.goto(live_server_url + "/accounts/login/")
    page.locator('input[name="username"]').fill("task-browser")
    page.locator('input[name="password"]').fill("local-test-only")
    page.get_by_role("button", name="Log In", exact=True).click()
    page.get_by_role("button", name="Web Tools", exact=True).click()
    page.get_by_role("link", name="Projects & Tasks", exact=True).click()
    expect(
        page.get_by_role("heading", name="Projects & tasks", exact=True)
    ).to_be_visible()
    page.get_by_role("link", name="New project", exact=True).click()
    page.get_by_label("Name:", exact=True).fill("Service requests")
    page.get_by_label("Category:", exact=True).fill("Customers")
    page.get_by_role("button", name="Save", exact=True).click()
    page.get_by_role("link", name="New task", exact=True).click()
    page.get_by_label("Title:", exact=True).fill("Confirm vendor delivery")
    page.get_by_label("Project:", exact=True).select_option(label="Service requests")
    page.get_by_label("Status:", exact=True).select_option("waiting")
    page.get_by_label("Next action:", exact=True).fill("Ask vendor for ETA")
    page.get_by_label("Waiting on:", exact=True).fill("Vendor")
    page.get_by_label("Follow up date:", exact=True).fill("2020-01-01")
    page.get_by_role("button", name="Save", exact=True).click()
    expect(
        page.get_by_role("heading", name="Confirm vendor delivery", exact=True)
    ).to_be_visible()
    page.get_by_label("Add a note", exact=True).fill("Called; waiting for reply")
    page.get_by_role("button", name="Add note", exact=True).click()
    expect(page.get_by_text("Called; waiting for reply", exact=True)).to_be_visible()
    page.get_by_role("link", name="← Projects & tasks", exact=True).click()
    page.get_by_role("link", name="Follow-up due").click()
    expect(
        page.get_by_role("link", name="Confirm vendor delivery", exact=True)
    ).to_be_visible()
    page.get_by_role("link", name="Confirm vendor delivery", exact=True).click()
    page.get_by_role("link", name="Edit task", exact=True).click()
    page.get_by_label("Status:", exact=True).select_option("done")
    page.get_by_role("button", name="Save", exact=True).click()
    page.get_by_role("link", name="← Projects & tasks", exact=True).click()
    expect(
        page.get_by_role("link", name="Confirm vendor delivery", exact=True)
    ).to_have_count(0)
    page.get_by_role("link", name="Closed", exact=True).click()
    expect(
        page.get_by_role("link", name="Confirm vendor delivery", exact=True)
    ).to_be_visible()
    page.get_by_role("link", name="Cash Drawer Audit", exact=True).last.click()
    expect(page.locator('input[name="ebms_balance"]')).to_be_visible()

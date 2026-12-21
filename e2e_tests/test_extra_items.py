from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from django.conf import settings
from django.contrib.auth.models import User
from django.db import connections
from django.test import Client
from inventory.models import TruckLoad
from playwright.sync_api import expect


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
def test_extra_item_workflow_without_admin(page, live_server):
    def setup():
        try:
            client = Client()
            client.force_login(User.objects.create_user("planner"))
            TruckLoad.objects.create(year=2026, load_number=53)
            TruckLoad.objects.create(year=2026, load_number=54)
            return client.cookies[settings.SESSION_COOKIE_NAME].value
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=1) as executor:
        session = executor.submit(setup).result()
    page.context.add_cookies(
        [
            {
                "name": settings.SESSION_COOKIE_NAME,
                "value": session,
                "url": live_server.url,
            }
        ]
    )
    script = Path(settings.BASE_DIR) / "static/js/extra_items.js"

    def route_request(route):
        if not route.request.url.startswith(live_server.url + "/"):
            route.abort()
        elif "/static/js/extra_items.js" in route.request.url:
            route.fulfill(path=script, content_type="application/javascript")
        else:
            route.continue_()

    page.route("**/*", route_request)
    page.goto(live_server.url + "/delivery/extra-load-items/")
    page.locator("[data-extra-edit]").click()
    page.locator("#id_name").fill("Patio set")
    page.locator("#id_po_number").fill("M123456")
    page.locator("#extra-editor [type=submit]").click()
    expect(page.locator("#unassigned-items")).to_contain_text("Patio set")
    page.locator("#extra-search").fill("M123456")
    page.locator("#unassigned-items [data-task=move]").click()
    page.get_by_role("button", name="2026-53").click()
    expect(page.locator("#assigned-items")).to_contain_text("2026-53")
    page.locator("#assigned-items [data-extra-edit]").click()
    page.locator("#id_name").fill("Dining set")
    page.locator("#extra-editor [type=submit]").click()
    expect(page.locator("#assigned-items")).to_contain_text("Dining set")
    page.locator("#assigned-items [data-task=move]").click()
    page.get_by_role("button", name="2026-54").click()
    expect(page.locator("#assigned-items")).to_contain_text("2026-54")
    page.locator("#assigned-items [data-task=receive]").click()
    page.locator("#extra-confirm").click()
    expect(page.locator("#received-items")).to_contain_text("Dining set")
    expect(page.locator("#extra-search")).to_have_value("M123456")
    page.locator("#received-items [data-task=reopen]").click()
    page.locator("#extra-confirm").click()
    expect(page.locator("#assigned-items")).to_contain_text("Dining set")
    page.locator("#assigned-items [data-task=unassign]").click()
    page.locator("#extra-confirm").click()
    page.get_by_role("link", name="Dining set").click()
    expect(page.locator("#extra-workspace")).to_contain_text("Receipt reversed")
    expect(page.locator("#extra-workspace")).to_contain_text("2026 Load #53")

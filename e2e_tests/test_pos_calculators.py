from concurrent.futures import ThreadPoolExecutor

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import connections
from django.test import Client
from playwright.sync_api import expect


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
def test_scientific_and_sale_calculators_share_navigation(page, live_server):
    def make_session():
        try:
            user = get_user_model().objects.create_user("calculator-browser")
            client = Client()
            client.force_login(user)
            return client.cookies[settings.SESSION_COOKIE_NAME].value
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=1) as executor:
        session = executor.submit(make_session).result()
    page.context.add_cookies(
        [
            {
                "name": settings.SESSION_COOKIE_NAME,
                "value": session,
                "url": live_server.url,
            }
        ]
    )
    page.goto(live_server.url + "/pos/calculator/")
    expect(page.get_by_role("link", name="Scientific calculator")).to_have_attribute(
        "aria-current", "page"
    )
    page.locator('[data-action="2"]').click()
    page.locator('[data-action="add"]').click()
    page.locator('[data-action="3"]').click()
    page.locator('[data-action="enter"]').click()
    expect(page.locator("#calc-result")).to_have_text("5")

    page.get_by_role("link", name="Find sale price").click()
    page.get_by_label("Retail price").fill("1000")
    page.get_by_label("Discount").fill("20")
    page.get_by_role("button", name="Calculate", exact=True).click()
    expect(page.locator(".card-body [role=status]")).to_contain_text("$800.00")
    expect(page.locator(".card-body [role=status]")).to_contain_text("$200.00")
    page.get_by_role("link", name="Scientific calculator").click()
    expect(page.locator("#calc-screen")).to_be_visible()

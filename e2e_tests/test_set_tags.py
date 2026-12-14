import os
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import pytest
from django.conf import settings
from inventory.set_tag_models import SetTagItem


@pytest.fixture
def set_tag_data(client, test_user):
    item = SetTagItem.objects.create(
        description="Coastal furniture set",
        item_number="SET-1",
        ebms_po_number="PO-601",
        ebms_invoice_number="INV-601",
        quantity_available=3,
        marketing_link="https://greenacres.info/furniture/example",
    )
    client.force_login(test_user)
    return item, client.cookies[settings.SESSION_COOKIE_NAME].value


@pytest.fixture
def set_tag_browser(live_server, set_tag_data):
    api = pytest.importorskip("playwright.sync_api")
    with api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True, channel=os.environ.get("CROSSCUT_TEST_BROWSER_CHANNEL")
        )
        yield browser
        browser.close()


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
def test_set_tag_sale_and_mobile_layout(
    set_tag_browser, set_tag_data, live_server, tmp_path
):
    """Exercise the actual authenticated form, CSRF, redirect and updated balance."""
    item, session_key = set_tag_data
    page = set_tag_browser.new_page(viewport={"width": 1440, "height": 1000})
    page.context.add_cookies(
        [
            {
                "name": settings.SESSION_COOKIE_NAME,
                "value": session_key,
                "url": live_server.url,
            }
        ]
    )
    try:
        page.goto(live_server.url + "/inventory/set-tags/")
        assert page.get_by_role("heading", name="Set Tags / Set Invoices").is_visible()
        assert page.get_by_text("PO-601", exact=True).is_visible()
        page.get_by_role("link", name="Mark sold", exact=True).click()
        page.get_by_label("Quantity:", exact=True).fill("2")
        page.get_by_label("Note:", exact=True).fill("Store sale")
        with patch("inventory.services.set_tags.deliver_sale_safely"):
            page.get_by_role("button", name="Record sale", exact=True).click()
            page.wait_for_url(live_server.url + f"/inventory/set-tags/{item.pk}/")
            assert page.get_by_text(
                "Recorded 2 sold; 1 remaining.", exact=True
            ).is_visible()
        assert page.locator("tbody tr").count() == 1
        assert page.locator("tbody tr td").nth(2).inner_text() == "2"
        assert page.locator("tbody tr td").nth(3).inner_text() == "1"
        page.screenshot(path=str(tmp_path / "set-tag-desktop.png"), full_page=True)
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.get_by_role("button", name="Record sale", exact=True).is_visible()
        sale_form = page.locator("form").filter(
            has=page.get_by_role("button", name="Record sale", exact=True)
        )
        assert sale_form.bounding_box()["width"] <= 390
        page.screenshot(path=str(tmp_path / "set-tag-mobile.png"), full_page=True)
    finally:
        page.close()


@pytest.fixture
def set_tag_staff_data(client, test_user):
    test_user.is_staff = True
    test_user.save(update_fields=["is_staff"])
    client.force_login(test_user)
    return client.cookies[settings.SESSION_COOKIE_NAME].value


@pytest.fixture
def set_tag_staff_browser(live_server, set_tag_staff_data):
    # The staff/session fixture must finish before Playwright starts its loop.
    api = pytest.importorskip("playwright.sync_api")
    with api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True, channel=os.environ.get("CROSSCUT_TEST_BROWSER_CHANNEL")
        )
        yield browser
        browser.close()


def item_link_state():
    # Follow the designer tests' worker-thread pattern for ORM during Playwright.
    def read():
        from django.db import connections

        try:
            return SetTagItem.objects.values(
                "product_url", "photos_url", "quantity_available"
            ).get(description="Linked chair")
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=1) as executor:
        return executor.submit(read).result()


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
def test_set_tag_item_links_entry(
    set_tag_staff_browser, set_tag_staff_data, live_server
):
    session_key = set_tag_staff_data
    page = set_tag_staff_browser.new_page()
    page.context.add_cookies(
        [
            {
                "name": settings.SESSION_COOKIE_NAME,
                "value": session_key,
                "url": live_server.url,
            }
        ]
    )
    try:
        page.goto(live_server.url + "/inventory/set-tags/")
        page.get_by_role("link", name="Add item").click()
        page.get_by_label("Description:", exact=True).fill("Linked chair")
        page.get_by_label("Product page link:", exact=True).fill(
            "https://example.com/chair"
        )
        page.get_by_label("Google Drive photos link:", exact=True).fill(
            "https://drive.google.com/drive/folders/chair"
        )
        page.get_by_role("button", name="Save item").click()
        assert (
            page.get_by_role("link", name="Open product page").get_attribute("href")
            == "https://example.com/chair"
        )
        assert (
            page.get_by_role("link", name="Open google drive photos").get_attribute(
                "href"
            )
            == "https://drive.google.com/drive/folders/chair"
        )
        created = item_link_state()
        assert created["photos_url"] == "https://drive.google.com/drive/folders/chair"
        page.get_by_role("link", name="Edit item").click()
        assert (
            page.get_by_label("Product page link:", exact=True).input_value()
            == created["product_url"]
        )
        page.get_by_label("Product page link:", exact=True).fill(
            "ftp://example.com/unsafe"
        )
        page.get_by_role("button", name="Save item").click()
        assert page.get_by_text("Enter a valid URL.", exact=True).is_visible()
        created = item_link_state()
        assert created["product_url"] == "https://example.com/chair"
        page.get_by_label("Product page link:", exact=True).fill("")
        page.get_by_label("Google Drive photos link:", exact=True).fill("")
        page.get_by_role("button", name="Save item").click()
        assert page.get_by_role("link", name="Open product page").count() == 0
        created = item_link_state()
        assert created["product_url"] == created["photos_url"] == ""
        assert created["quantity_available"] == 1
    finally:
        page.close()

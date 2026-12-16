import os
from unittest.mock import patch

import pytest
from django.conf import settings
from django.utils import timezone
from inventory.set_tag_models import SetTagAuditSnapshot, SetTagItem


@pytest.fixture
def audit_session(client, test_user):
    test_user.is_staff = True
    test_user.save(update_fields=["is_staff"])
    client.force_login(test_user)
    SetTagItem.objects.create(
        description="Audit fixture chair",
        location="Marietta",
        item_number="001",
        quantity_available=2,
    )
    for source in ("stock", "sale", "photos"):
        SetTagAuditSnapshot.objects.create(
            source=source,
            data={
                "rows": [],
                "complete": False,
                "checked_at": timezone.now().isoformat(),
                "error": "Deliberate source failure",
            },
        )
    return client.cookies[settings.SESSION_COOKIE_NAME].value


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
def test_staff_audit_entry_pdf_correction_and_explicit_sale(live_server, audit_session):
    api = pytest.importorskip("playwright.sync_api")
    with patch(
        "inventory.services.set_tags.deliver_sale_safely"
    ) as delivery, api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True,
            executable_path=os.environ.get("CROSSCUT_TEST_BROWSER_EXECUTABLE"),
            channel=os.environ.get("CROSSCUT_TEST_BROWSER_CHANNEL"),
        )
        page = browser.new_page()
        page.context.add_cookies(
            [
                {
                    "name": settings.SESSION_COOKIE_NAME,
                    "value": audit_session,
                    "url": live_server.url,
                }
            ]
        )
        try:
            page.goto(live_server.url + "/inventory/set-tags/")
            page.get_by_role("link", name="Website & photo audit").click()
            assert page.get_by_text("Audit fixture chair", exact=True).is_visible()
            assert page.get_by_text(
                "Website stale/not checked; absence suppressed", exact=True
            ).is_visible()
            pdf = page.request.get(
                live_server.url
                + page.get_by_role("link", name="Print PDF").get_attribute("href")
            )
            assert pdf.status == 200 and pdf.body().startswith(b"%PDF")
            assert delivery.call_count == 0
            page.get_by_role("link", name="Confirm or correct links").click()
            page.get_by_label("Product page link:", exact=True).fill(
                "https://www.greenacresoutdoor.com/product/chair/"
            )
            page.get_by_role("button", name="Save item").click()
            assert page.get_by_role("link", name="Open product page").is_visible()
            page.get_by_label("Quantity:", exact=True).fill("1")
            page.get_by_role("button", name="Record sale").click()
            assert page.get_by_text(
                "Recorded 1 sold; 1 remaining.", exact=True
            ).is_visible()
            assert delivery.call_count == 1
        finally:
            browser.close()

from pathlib import Path

import pytest
from django.conf import settings
from django.contrib.auth.models import Permission, User
from django.test import Client, override_settings
from playwright.sync_api import expect
from pos.models import DeliveryPriceGroup, ZipDeliveryRate


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
def test_webtools_map_click_search_preview_save_reload(page, live_server):
    user = User.objects.create_user("zip-map-browser", is_staff=True)
    user.user_permissions.add(Permission.objects.get(codename="change_zipdeliveryrate"))
    client = Client()
    client.force_login(user)
    page.context.add_cookies(
        [
            {
                "name": settings.SESSION_COOKIE_NAME,
                "value": client.cookies[settings.SESSION_COOKIE_NAME].value,
                "url": live_server.url,
            }
        ]
    )
    old = DeliveryPriceGroup.objects.create(name="Browser Old", wide_10_12=97)
    new = DeliveryPriceGroup.objects.create(name="Browser New", wide_10_12=123)
    for code in ["30064", "28903", "00501"]:
        ZipDeliveryRate.objects.create(zip_code=code, delivery_price_group=old)
    fixture = (
        Path(__file__).resolve().parents[1]
        / "greenacres/pos/fixtures/zcta_test.geojson"
    )
    with override_settings(ZCTA_BOUNDARY_FILE=str(fixture)):
        page.goto(live_server.url + "/pos/")
        page.get_by_role("link", name="Web Tools", exact=True).click()
        page.get_by_role("link", name="ZIP Delivery Groups", exact=True).click()
        expect(page.locator("#boundary-status")).to_contain_text(
            "offline-fixture-v1", timeout=30000
        )
        expect(page.locator(".leaflet-marker-icon")).to_have_count(1)
        shape = page.locator("path.leaflet-interactive").first
        shape.hover(position={"x": 10, "y": 10})
        expect(page.locator(".leaflet-tooltip")).to_contain_text("ZIP 30064")
        shape.click(position={"x": 10, "y": 10})
        expect(page.locator('input[value="30064"]')).to_be_checked()
        page.get_by_label("Search ZIP or current group").fill("28903")
        expect(page.locator('input[value="30064"]')).not_to_be_visible()
        page.locator('input[value="28903"]').check()
        expect(page.locator("#selected-count")).to_have_text("2 ZIPs selected")
        page.get_by_label("Existing delivery group").select_option(str(new.pk))
        page.get_by_role("button", name="Preview changes", exact=True).click()
        expect(page.get_by_role("region", name="Assignment preview")).to_contain_text(
            "Browser Old"
        )
        assert not ZipDeliveryRate.objects.exclude(delivery_price_group=old).exists()
        page.get_by_role("button", name="Save assignments", exact=True).click()
        expect(page.get_by_text("Saved 2 ZIP delivery assignments.")).to_be_visible()
        page.reload()
        expect(page.locator('.zip-row[data-search^="28903"]')).to_contain_text(
            "Browser New"
        )
        expect(page.locator('.zip-row[data-search^="00501"]')).to_contain_text(
            "Browser Old"
        )
        expect(page.locator("#boundary-status")).to_contain_text("offline-fixture-v1")
        shape = page.locator("path.leaflet-interactive").first
        shape.hover(position={"x": 10, "y": 10})
        expect(page.locator(".leaflet-tooltip")).to_contain_text("Browser New")
        page.goto(live_server.url + "/pos/delivery-calculator/lookup/?zip=28903")
        expect(page.locator("body")).to_contain_text("123.00")
    assert ZipDeliveryRate.objects.get(zip_code="28903").site_prep_price_group == old

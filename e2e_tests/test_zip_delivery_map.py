from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from django.conf import settings
from django.contrib.auth.models import Group, User
from django.db import connections
from django.test import Client, override_settings
from playwright.sync_api import expect
from pos.models import DeliveryPriceGroup, ZipDeliveryRate


def database(callback):
    """Keep ORM work outside Playwright's event-loop thread, as other E2E helpers do."""

    def run():
        try:
            return callback()
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=1) as executor:
        return executor.submit(run).result()


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
def test_webtools_map_click_search_preview_save_reload(page, live_server):
    def setup_data():
        user = User.objects.create_user("zip-map-browser")
        user.groups.add(Group.objects.get_or_create(name="Management")[0])
        client = Client()
        client.force_login(user)
        old = DeliveryPriceGroup.objects.create(name="Browser Old", wide_10_12=97)
        new = DeliveryPriceGroup.objects.create(name="Browser New", wide_10_12=123)
        for code in ["30064", "28903", "00501"]:
            ZipDeliveryRate.objects.create(zip_code=code, delivery_price_group=old)
        return old.pk, new.pk, client.cookies[settings.SESSION_COOKIE_NAME].value

    old_id, new_id, session = database(setup_data)
    page.context.add_cookies(
        [
            {
                "name": settings.SESSION_COOKIE_NAME,
                "value": session,
                "url": live_server.url,
            }
        ]
    )
    fixture = (
        Path(__file__).resolve().parents[1]
        / "greenacres/pos/fixtures/zcta_test.geojson"
    )
    with override_settings(ZCTA_BOUNDARY_FILE=str(fixture)):
        page.route("https://basemap.nationalmap.gov/**", lambda route: route.abort())
        # Threads share one test database connection. Avoid colliding with this poll.
        page.route("**/notifications/api/**", lambda route: route.abort())
        page.goto(live_server.url + "/pos/")
        page.get_by_role("button", name="Management", exact=True).click()
        page.get_by_role("link", name="ZIP Delivery Groups", exact=True).click()
        expect(page.locator("#boundary-status")).to_contain_text(
            "offline-fixture-v1", timeout=30000
        )
        expect(page.locator("#street-status")).to_contain_text("Base map unavailable")
        expect(page.locator(".leaflet-tile-pane img")).to_have_count(0)
        expect(page.locator(".leaflet-marker-icon")).to_have_count(1)
        shape = page.locator("path.leaflet-interactive").first
        old_fill = shape.get_attribute("fill")
        expect(page.locator("#zip-legend")).to_contain_text("Browser Old")
        expect(page.locator("#zip-legend")).to_contain_text("Browser New")
        expect(page.locator("#lasso-mode")).to_have_value("contained")
        for mode, count in [("contained", 0), ("greedy", 1)]:
            page.locator("#lasso-mode").select_option(mode)
            page.locator("#lasso").click()
            page.locator("#zip-map").scroll_into_view_if_needed()
            box = shape.bounding_box()
            x, y = box["x"] + 12, box["y"] + 12
            page.mouse.move(x, y)
            page.mouse.down()
            for dx, dy in [(30, 0), (30, 30), (0, 30)]:
                page.mouse.move(x + dx, y + dy)
            page.mouse.up()
            expect(page.locator("#lasso-status")).to_contain_text(
                f"Added {count} delivery ZIPs"
            )
        page.locator('input[value="30064"]').uncheck()
        shape.hover(position={"x": 10, "y": 10})
        expect(page.locator(".leaflet-tooltip")).to_contain_text("ZIP 30064")
        shape.click(position={"x": 10, "y": 10})
        expect(page.locator('input[value="30064"]')).to_be_checked()
        expect(shape).to_have_attribute("fill", "#d00083")
        expect(page.locator("#zip-info")).to_contain_text("Marietta, GA")
        expect(page.locator("#zip-info a")).to_have_count(2)
        expect(shape).to_have_css("filter", 'url("#zip-inset")')
        with page.expect_popup() as details:
            page.get_by_role("link", name="ZIP details").click()
        expect(details.value.locator("h2")).to_contain_text("Marietta, GA")
        details.value.locator("#id_wide_10_12").fill("49.50")
        details.value.get_by_role("button", name="Save ZIP prices").click()
        expect(details.value.locator("#prices")).to_contain_text("Custom")
        details.value.close()
        with page.expect_popup() as shared:
            page.locator("#zip-legend").get_by_role("link", name="Browser Old").click()
        group_page = shared.value
        group_page.locator("#id_wide_10_12").fill("111.25")
        group_page.get_by_role("button", name="Review group prices").click()
        expect(group_page.locator("#custom-review")).to_contain_text("49.50")
        expect(group_page.locator("#custom-review")).to_contain_text("111.25")
        group_page.get_by_role("button", name="Save group prices").click()
        expect(group_page.locator("#id_wide_10_12")).to_have_value("111.25")
        group_page.close()
        page.get_by_label("Search ZIP or current group").fill("28903")
        expect(page.locator('input[value="30064"]')).not_to_be_visible()
        page.locator('input[value="28903"]').check()
        expect(page.locator("#selected-count")).to_have_text("2 ZIPs selected")
        page.get_by_label("Existing delivery group").select_option(str(new_id))
        page.get_by_role("button", name="Preview changes", exact=True).click()
        expect(page.get_by_role("region", name="Assignment preview")).to_contain_text(
            "Browser Old"
        )
        assert not database(
            lambda: ZipDeliveryRate.objects.exclude(
                delivery_price_group_id=old_id
            ).exists()
        )
        # The page script loads after Leaflet. Wait for it before changing the form.
        expect(page.locator("#boundary-status")).to_contain_text("offline-fixture-v1")
        page.locator('input[value="28903"]').uncheck()
        expect(page.locator("#zip-preview")).to_have_count(0)
        page.locator('input[value="28903"]').check()
        page.get_by_role("button", name="Preview changes", exact=True).click()
        page.get_by_role("button", name="Clear all custom prices").click()
        page.get_by_role("button", name="Save assignments", exact=True).click()
        assert (
            database(
                lambda: ZipDeliveryRate.objects.get(
                    zip_code="30064"
                ).delivery_overrides_cents
            )
            == {}
        )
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
        assert shape.get_attribute("fill") != old_fill
        shape.hover(position={"x": 10, "y": 10})
        expect(page.locator(".leaflet-tooltip")).to_contain_text("Browser New")
        page.goto(live_server.url + "/pos/delivery-calculator/lookup/?zip=28903")
        expect(page.locator("body")).to_contain_text("123.00")
    assert (
        database(
            lambda: ZipDeliveryRate.objects.values_list(
                "site_prep_price_group_id", flat=True
            ).get(zip_code="28903")
        )
        == old_id
    )


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("native", [True, False])
def test_map_fullscreen_wheel_zoom_and_boundary_reuse(page, live_server, native):
    def setup_data():
        user = User.objects.create_user("zip-map-fullscreen")
        user.groups.add(Group.objects.get_or_create(name="Management")[0])
        client = Client()
        client.force_login(user)
        group = DeliveryPriceGroup.objects.create(name="Browser", wide_10_12=97)
        ZipDeliveryRate.objects.create(zip_code="30064", delivery_price_group=group)
        return client.cookies[settings.SESSION_COOKIE_NAME].value

    page.context.add_cookies(
        [
            {
                "name": settings.SESSION_COOKIE_NAME,
                "value": database(setup_data),
                "url": live_server.url,
            }
        ]
    )
    if not native:
        page.add_init_script("delete Element.prototype.requestFullscreen")
    page.route("https://basemap.nationalmap.gov/**", lambda route: route.abort())
    # Threads share one test database connection. Avoid colliding with this poll.
    page.route("**/notifications/api/**", lambda route: route.abort())
    requests = []
    page.on(
        "request",
        lambda request: "/boundaries/" in request.url and requests.append(request.url),
    )
    page.goto(live_server.url + "/webtools/zip-delivery-map/")
    expect(page.locator("#boundary-status")).to_contain_text(
        "Census ZCTA", timeout=30000
    )
    area = page.locator("#zip-map")
    button = page.locator("#zip-fullscreen")
    small = area.bounding_box()
    button.click()
    expect(button).to_have_text("Exit full screen")
    expect(button).to_have_attribute("aria-pressed", "true")
    assert page.evaluate("Boolean(document.fullscreenElement)") is native
    assert area.bounding_box()["height"] > small["height"]
    expect(page.locator("#lasso")).to_be_in_viewport()
    expect(page.locator("#zip-legend")).to_be_in_viewport()
    page.locator("#lasso").click()
    expect(page.locator("#lasso")).to_have_text("Cancel lasso")
    page.locator("#lasso").click()

    # The wheel zooms. Going back to a loaded area does not request it again.
    page.wait_for_timeout(500)
    before = page.locator("path.leaflet-interactive").count()
    box = area.bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    loaded = len(requests)
    page.mouse.wheel(0, -120)
    page.wait_for_function(
        "n => document.querySelectorAll('path.leaflet-interactive').length < n",
        arg=before,
    )
    page.wait_for_timeout(300)
    assert len(requests) == loaded
    page.mouse.wheel(0, 600)
    page.wait_for_function(
        "n => document.querySelectorAll('path.leaflet-interactive').length > n",
        arg=before,
    )
    assert len(requests) > loaded
    assert "detail=coarse" in requests[-1]

    # Leaving full screen cancels an unfinished lasso.
    page.locator("#lasso").click()
    button.click()
    expect(button).to_have_text("Full screen")
    expect(page.locator("#lasso")).to_have_text("Draw lasso")
    expect(page.locator("#lasso-mode")).to_be_enabled()
    button.click()
    expect(button).to_have_text("Exit full screen")

    # The group form is below the map, so its shortcut leaves full screen.
    page.evaluate("document.querySelector('input[value=\"30064\"]').click()")
    page.get_by_role("button", name="Change group for selection").click()
    expect(button).to_have_text("Full screen")
    expect(page.locator("#zip-group")).to_be_focused()
    assert page.evaluate("document.fullscreenElement") is None
    assert area.bounding_box()["height"] == small["height"]
    if not native:
        button.click()
        expect(button).to_have_text("Exit full screen")
        page.keyboard.press("Escape")
        expect(button).to_have_text("Full screen")

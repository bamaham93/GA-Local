import os
from concurrent.futures import ThreadPoolExecutor

import pytest
from django.conf import settings
from django.db import connections
from inventory.set_tag_models import SetTagCollection, SetTagItem, SetTagSale


def database_check(callback):
    def run():
        try:
            return callback()
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=1) as executor:
        return executor.submit(run).result()


@pytest.fixture
def collection_browser_data(client, test_user):
    test_user.is_staff = test_user.is_superuser = True
    test_user.save()
    primary = SetTagCollection.objects.create(name="Winter", highlight_color="#112233")
    secondary = SetTagCollection.objects.create(
        name="Autumn", highlight_color="#abcdef"
    )
    item = SetTagItem.objects.create(
        description="Shared chair",
        collection=primary,
        quantity_available=7,
        color="Oak",
    )
    client.force_login(test_user)
    return (
        item.pk,
        primary.pk,
        secondary.pk,
        client.cookies[settings.SESSION_COOKIE_NAME].value,
    )


@pytest.fixture
def collection_browser(live_server, collection_browser_data):
    api = pytest.importorskip("playwright.sync_api")
    with api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True,
            executable_path=os.environ.get("CROSSCUT_TEST_BROWSER_EXECUTABLE"),
        )
        yield browser
        browser.close()


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
def test_collection_colors_membership_and_stale_edit_in_browser(
    collection_browser, collection_browser_data, live_server, tmp_path
):
    from playwright.sync_api import expect

    item_id, primary_id, secondary_id, session = collection_browser_data
    context = collection_browser.new_context(viewport={"width": 1440, "height": 1000})
    context.add_cookies(
        [
            {
                "name": settings.SESSION_COOKIE_NAME,
                "value": session,
                "url": live_server.url,
            }
        ]
    )
    page = context.new_page()
    list_url = live_server.url + "/inventory/set-tags/"
    edit_url = list_url + f"{item_id}/edit/"
    colors_url = live_server.url + "/admin/inventory/settagcollection/"
    color_url = colors_url + f"{primary_id}/change/"

    def save_collection():
        with page.expect_response(
            lambda response: response.url == color_url
            and response.request.method == "POST"
        ) as saved:
            page.get_by_role("button", name="Save", exact=True).click()
        return saved.value

    def expect_collection_saved():
        assert save_collection().status == 302
        page.wait_for_url(colors_url)

    try:
        page.goto(list_url)
        page.get_by_role("link", name="Set Tag Collections", exact=True).click()
        page.get_by_role("link", name="Winter", exact=True).click()
        picker = page.get_by_label("Choose collection highlight color", exact=True)
        picker.fill("#448844")
        picker.dispatch_event("change")
        assert page.locator("#id_highlight_color").input_value() == "#448844"
        expect_collection_saved()
        assert (
            database_check(
                lambda: SetTagCollection.objects.get(pk=primary_id).highlight_color
            )
            == "#448844"
        )
        page.goto(color_url)
        page.locator("#id_highlight_color").fill("invalid")
        assert save_collection().status == 200
        expect(
            page.get_by_text("Use a six-digit hex color, e.g. #4B8B3B.", exact=True)
        ).to_be_visible()
        assert (
            database_check(
                lambda: SetTagCollection.objects.get(pk=primary_id).highlight_color
            )
            == "#448844"
        )
        page.locator("#id_highlight_color").fill("")
        expect_collection_saved()
        assert (
            database_check(
                lambda: SetTagCollection.objects.get(pk=primary_id).highlight_color
            )
            == ""
        )
        page.goto(color_url)
        page.locator("#id_highlight_color").fill("#112233")
        expect_collection_saved()
        page.goto(edit_url)
        page.get_by_label("Additional sale collections:", exact=True).select_option(
            [str(secondary_id), str(primary_id)]
        )
        page.get_by_role("button", name="Save item", exact=True).click()
        page.get_by_role("link", name="Edit item", exact=True).click()
        assert page.locator("#id_additional_collections").evaluate(
            "e => Array.from(e.selectedOptions, o => o.value)"
        ) == [str(secondary_id)]

        def state():
            item = SetTagItem.objects.get(pk=item_id)
            return (
                item.collection_id,
                item.quantity_available,
                list(item.additional_collections.values_list("pk", flat=True)),
                SetTagSale.objects.count(),
            )

        assert database_check(state) == (primary_id, 7, [secondary_id], 0)
        # An old edit must not silently clear memberships after a newer edit.
        old = context.new_page()
        old.goto(edit_url)
        page.get_by_label("Description:", exact=True).fill("Shared chair revised")
        page.get_by_role("button", name="Save item", exact=True).click()
        expect(page.get_by_role("link", name="Edit item", exact=True)).to_be_visible()
        old.get_by_label("Additional sale collections:", exact=True).select_option([])
        old.get_by_role("button", name="Save item", exact=True).click()
        expect(
            old.get_by_text("This item changed while you were editing it.", exact=False)
        ).to_be_visible()
        assert database_check(state) == (primary_id, 7, [secondary_id], 0)
        old.close()
        backgrounds = []
        for sale_id, color in ((primary_id, "#112233"), (secondary_id, "#abcdef")):
            page.goto(list_url + f"?collection={sale_id}")
            row = page.locator(f'tr[data-item-id="{item_id}"]')
            assert row.count() == 1
            assert row.get_attribute("style") == f"--sale-color: {color}"
            assert row.locator(".sale-chip").count() == 2
            assert page.get_by_text("1 items · Page 1 of 1", exact=True).is_visible()
            for theme in ("light", "dark"):
                page.locator("html").evaluate(
                    "(e, theme) => e.setAttribute('data-bs-theme', theme)", theme
                )
                cells = row.locator("td").evaluate_all(
                    "es => es.map(e => ({bg: getComputedStyle(e).backgroundColor, fg: getComputedStyle(e).color, shadow: getComputedStyle(e).boxShadow}))"
                )
                assert len({c["bg"] for c in cells}) == 1
                assert cells[0]["bg"] != "rgba(0, 0, 0, 0)"
                assert row.get_by_role("link", name="Mark sold").is_visible()
                page.screenshot(
                    path=str(tmp_path / f"collection-{sale_id}-{theme}.png"),
                    full_page=True,
                )
                backgrounds.append(cells[0]["bg"])
        assert backgrounds[0] != backgrounds[2]
        page.goto(list_url)
        assert (
            page.locator(f'tr[data-item-id="{item_id}"]').get_attribute("style")
            == "--sale-color: #112233"
        )
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.get_by_role(
            "link", name="Shared chair revised", exact=True
        ).is_visible()
        page.screenshot(path=str(tmp_path / "collections-mobile.png"), full_page=True)
        page.goto(edit_url)
        page.get_by_label("Additional sale collections:", exact=True).select_option([])
        page.get_by_role("button", name="Save item", exact=True).click()
        expect(page.get_by_role("link", name="Edit item", exact=True)).to_be_visible()
        assert database_check(state) == (primary_id, 7, [], 0)
    finally:
        context.close()

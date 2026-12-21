import pytest
from inventory.designer_import import STYLE_IDS
from inventory.models import Shed

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def test_style_photos_match_inventory_on_desktop_and_mobile(page, live_server):
    page.goto(live_server.url + "/designer/")
    page.get_by_role("button", name="Start Designing").click()
    tiles = page.locator(".tile[data-style]")
    assert set(STYLE_IDS) == set(Shed.Style.values)
    assert tiles.all_text_contents() == [str(label) for _, label in Shed.Style.choices]
    assert (
        tiles.evaluate_all(
            """async tiles => Promise.all(tiles.map(async tile => {
            const img = tile.querySelector('img');
            await img.decode();
            return img.naturalWidth >= 360 &&
                img.src.endsWith('/styles/' + tile.dataset.style + '.webp')
                ? tile.dataset.style : null;
        }))"""
        )
        == list(STYLE_IDS.values())
    )
    for width in (1280, 375):
        page.set_viewport_size({"width": width, "height": 850})
        assert page.locator(".tiles").evaluate_all(
            "grids => grids.length > 0 && grids.every(el => el.scrollWidth <= el.clientWidth)"
        )
        page.locator('[data-style="studio"]').click()
        selected = page.locator("[data-style][aria-pressed=true]")
        assert selected.inner_text() == "Studio"
        page.locator('[data-style="cape-cod"]').click()
        assert selected.inner_text() == "Cape Cod"


def test_catalog_options_survive_reload_and_filter_by_style(page, live_server):
    from concurrent.futures import ThreadPoolExecutor

    from django.db import connections
    from inventory.models import ShedOption

    def seed():
        try:
            for code in ("SOCD", "SOTD", "SOW1836", "SOCDD", "SOFD", "SOD"):
                ShedOption.objects.get_or_create(code=code, defaults={"name": code})
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=1) as pool:
        pool.submit(seed).result()

    page.goto(live_server.url + "/designer/")
    page.get_by_role("button", name="Start Designing").click()
    assert page.locator(".dormer-tiles").count() == 0
    page.locator('[data-style="classic"]').click()
    assert page.locator(".dormer-tiles button").count() == 5
    country = page.locator(".dormer-tiles button").filter(
        has=page.get_by_text("Country Dormer", exact=True)
    )
    country.click()
    assert (
        page.locator('[data-set="trimLevel"][aria-checked=true]').inner_text()
        == "New England Deluxe"
    )
    page.locator('[data-set="trimLevel"]').first.click()
    assert (
        page.locator('[data-set="trimLevel"][aria-checked=true]').inner_text()
        == "New England Deluxe"
    )
    page.reload()
    page.locator(".dormer-tiles button[aria-pressed=true]").wait_for(state="attached")
    assert country.get_attribute("aria-pressed") == "true"
    if page.locator("#welcome").is_visible():
        page.get_by_role("button", name="Start Designing").click()
    page.locator('[data-style="dutch-barn"]').click()
    assert country.count() == 0
    assert page.locator(".dormer-tiles button").inner_text() == "Transom Dormer"
    assert page.locator('[data-add="win18x36"]').count() == 1


def test_offered_sizes_and_garage_layout(page, live_server):
    page.goto(live_server.url + "/designer/")
    page.get_by_role("button", name="Start Designing").click()
    sizes = page.evaluate(
        """async () => {
        const { STYLES, sizesFor } = await import('/static/shed_designer/data.js');
        return STYLES.flatMap(st => sizesFor(st));
    }"""
    )
    for width, length in sizes:
        assert str(width) in Shed.Width.values and width != 14
        assert str(length) in Shed.Length.values
    page.locator('[data-style="double-wide-garage"]').click()
    page.locator('[data-toggle="size"]').click()
    for size in ("24x22", "20x20", "24x26"):
        page.locator(f'[data-size="{size}"]').click()
        state = page.evaluate("JSON.parse(atob(location.hash.slice(3)))")
        assert len(state["walls"]["left"]) == 2
        assert all(item["type"] == "garage" for item in state["walls"]["left"])
        assert state["vents"]["ridge"]


def test_vinyl_and_studio_height(page, live_server):
    page.goto(live_server.url + "/designer/")
    page.get_by_role("button", name="Start Designing").click()
    page.locator('[data-style="studio"]').click()
    page.locator('[data-toggle="size"]').click()
    page.locator('[data-size="12x16"]').click()
    assert "9' front / 6' back" in page.locator('[data-acc="style"]').inner_text()
    page.get_by_role("radio", name="Vinyl", exact=True).click()
    for label in ("New England Deluxe", "Signature"):
        page.get_by_role("radio", name=label, exact=True).click()
        state = page.evaluate("JSON.parse(atob(location.hash.slice(3)))")
        assert state["sidingMaterial"] == "vinyl"
        assert state["siding"] == "lap"
    page.get_by_role("radio", name="Painted", exact=True).click()
    state = page.evaluate("JSON.parse(atob(location.hash.slice(3)))")
    assert state["sidingMaterial"] == "paint"
    assert state["siding"] == "panel"

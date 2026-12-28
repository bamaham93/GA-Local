"""Row striping, hover and kit-shed rows must not cover a shed's color."""

import pytest
from playwright.sync_api import expect

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]

SLATE, WHITE = "rgb(75, 70, 64)", "rgb(255, 255, 255)"


@pytest.fixture
def session(client, django_user_model):
    from inventory.models import Shed, ShedOption
    from webtools.models import DesignerColorCatalog

    DesignerColorCatalog.objects.update_or_create(
        pk=1,
        defaults={
            "colors": [
                {"id": "paint:BuSla", "hex": "#4b4640"},
                {"id": "paint:Whi", "hex": "#ffffff"},
                {"id": "roof:DBla", "hex": "#2b2b2b"},
            ]
        },
    )
    kit = ShedOption.objects.create(name="Kit")
    for status in ("inv", "wl", "toord", "ordd"):
        for is_kit in (False, True):
            shed = Shed.objects.create(
                serial=f"{status}-{'kit' if is_kit else 'std'}",
                width="12",
                length="16",
                style="M",
                status=status,
                customer_code="GAGA",
                siding_color="BuSla",
                trim_color="Whi",
                roofing_color="DBla",
            )
            if is_kit:
                shed.options.add(kit)
    client.force_login(django_user_model.objects.create_user("colors", is_staff=True))
    return client.cookies["sessionid"].value


@pytest.mark.parametrize("width", [1280, 375])
@pytest.mark.parametrize(
    "path,rows",
    [("/inventory/", 2), ("/inventory/wishlist", 6), ("/reports/explorer/", 2)],
)
def test_color_shows_on_every_row(session, live_server, page, width, path, rows):
    page.context.add_cookies(
        [{"name": "sessionid", "value": session, "url": live_server.url}]
    )
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(f"{live_server.url}{path}")
    siding = page.locator("td.shed-color-cell", has_text="Burnished Slate")
    expect(siding).to_have_count(rows)
    page.screenshot(
        path=f"/tmp/shed-colors-{path.strip('/').replace('/', '-')}-{width}.png",
        full_page=True,
    )
    for index in range(rows):
        cell = siding.nth(index)
        for _ in range(2):  # at rest, then hovered
            expect(cell).to_have_css("background-color", SLATE)
            expect(cell).to_have_css("color", WHITE)
            # Bootstrap paints stripes and hover as a full-cell inset shadow.
            shadow = cell.evaluate("el => getComputedStyle(el).boxShadow")
            assert "9999px" not in shadow
            cell.hover()

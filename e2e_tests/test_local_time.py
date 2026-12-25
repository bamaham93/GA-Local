"""The browser tells CrossCut its time zone."""

from datetime import datetime, timezone

import pytest
from inventory.models import Shed, ShedSheet
from playwright.sync_api import expect

from .designer_helpers import designer_session_cookie
from .test_designer_import import in_database

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


@pytest.mark.parametrize(
    "zone, shown",
    [
        ("America/New_York", "Dec 24, 2026 9:15 p.m."),
        ("America/Los_Angeles", "Dec 24, 2026 6:15 p.m."),
    ],
)
def test_first_page_already_shows_local_time(browser, live_server, zone, shown):
    def make():
        shed = Shed.objects.create(
            serial="TZ", width="8", length="8", style="AFram", status="toord"
        )
        ShedSheet.objects.create(
            shed=shed, kind="extra", pdf=b"x", pages=1, fingerprint="x"
        )
        ShedSheet.objects.update(
            uploaded_at=datetime(2026, 12, 25, 2, 15, tzinfo=timezone.utc)
        )
        return shed.pk

    pk = in_database(make)
    context = browser.new_context(timezone_id=zone)
    cookie = designer_session_cookie("time-reader", staff=True)
    context.add_cookies(
        [{"name": "sessionid", "value": cookie, "url": live_server.url}]
    )
    page = context.new_page()
    loads = []
    page.on("domcontentloaded", lambda: loads.append(page.url))
    page.goto(f"{live_server.url}/inventory/sheds/{pk}/sheets/")
    expect(page.locator("body")).to_contain_text(
        shown.replace("a.m.", "AM").replace("p.m.", "PM")
    )
    page.reload()
    expect(page.locator("body")).to_contain_text("PM")
    assert len(loads) <= 3  # shown again once, then left alone
    context.close()

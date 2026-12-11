import base64
import json

import pytest
from django.test import Client
from playwright.sync_api import expect


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
def test_full_lite_single_door_and_optional_top_view_swings(
    page, live_server, test_user
):
    client = Client()
    client.force_login(test_user)
    page.context.add_cookies(
        [
            {
                "name": "sessionid",
                "value": client.cookies["sessionid"].value,
                "url": live_server.url,
            }
        ]
    )
    design = {
        "walls": {
            "front": [
                {
                    "type": "single",
                    "x": 0,
                    "finish": "fiberglass",
                    "lite": "15lite",
                    "hung": "ph80",
                }
            ],
            "back": [],
            "left": [{"type": "win18x27", "x": 0}],
            "right": [],
        }
    }
    fragment = base64.b64encode(json.dumps(design).encode()).decode()
    page.goto(live_server.url + "/designer/#d=" + fragment)
    page.get_by_role("button", name="Start Designing").click()
    page.get_by_role("button", name="Doors & Windows", exact=True).click()
    expect(page.get_by_label("Glass design")).to_have_value("15lite")
    page.get_by_label("Glass design").select_option("standard")
    page.get_by_label("Glass design").select_option("15lite")
    page.get_by_role("tab", name="Top View", exact=True).click()
    swings = page.get_by_label("Show door swings", exact=True)
    expect(swings).to_be_visible()
    expect(swings).not_to_be_checked()
    canvas = page.locator("#stage canvas")
    expect(canvas).to_be_visible()
    # Both mode changes and the swing toggle must affect the rendered plan.
    page.wait_for_timeout(200)
    without_swings = canvas.evaluate("el => el.toDataURL()")
    swings.check()
    page.wait_for_function(
        "before => document.querySelector('#stage canvas').toDataURL() !== before",
        arg=without_swings,
    )
    swings.uncheck()
    page.get_by_role("tab", name="3D", exact=True).click()
    expect(swings).not_to_be_visible()

"""Check the actual timber geometry in the POS site preparation viewer."""

import pytest
from playwright.sync_api import expect

from .designer_helpers import designer_session_cookie

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def test_retaining_wall_returns_follow_grade_and_cut_plane(page, live_server):
    session = designer_session_cookie("site-prep-viewer", staff=True)
    page.context.add_cookies(
        [{"name": "sessionid", "value": session, "url": live_server.url}]
    )

    def expose_model(route):
        response = route.fetch()
        route.fulfill(
            response=response, body=response.text() + "\nwindow.siteModel = model;"
        )

    page.route("**/pos/site-prep.js*", expose_model)
    page.goto(f"{live_server.url}/pos/site-prep/")
    page.wait_for_function("() => !!window.siteModel")

    def returns():
        return page.evaluate(
            """() => window.siteModel.children
                .filter(m => m.geometry.type === 'BoxGeometry'
                    && Math.abs(m.position.z) > 6 && m.geometry.parameters.width > 1)
                .map(m => [Math.sign(m.position.z),
                    m.position.x - m.geometry.parameters.width / 2,
                    m.position.x + m.geometry.parameters.width / 2])"""
        )

    assert not returns()
    page.locator("#wall").check()
    expect(page.locator("#reference")).to_be_visible()
    # A 16-inch drop over 16 feet meets the pad six feet uphill of center.
    assert {tuple(row) for row in returns()} == {(-1, -6, 8), (1, -6, 8)}
    page.locator("[data-mode=cut]").click()
    assert {tuple(row) for row in returns()} == {(-1, -6, 8)}
    page.locator("#presets button").first.click()
    assert {tuple(row) for row in returns()} == {(-1, -8, 8)}
    page.locator("#wall").uncheck()
    assert not returns()

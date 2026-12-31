"""Backyards and the shipping yard: on by default on screen, plain in everything saved or printed."""

import base64
from io import BytesIO

import pytest
from PIL import Image
from playwright.sync_api import expect

from .designer_helpers import designer_session_cookie
from .test_load_real_view import review  # noqa: F401 - used as a fixture

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]
PLAIN = (247, 247, 247)  # the viewer's own background


def corner(url):
    """The top-left pixel of a picture given as a data URL."""
    picture = Image.open(BytesIO(base64.b64decode(url.split(",")[1])))
    return picture.convert("RGB").getpixel((3, 3))


def on_screen(page, selector="#stage canvas"):
    page.wait_for_timeout(300)
    return corner(page.locator(selector).evaluate("el => el.toDataURL()"))


def saved_picture(page):
    with page.expect_download() as download:
        page.get_by_label("Download image").click()
    with open(download.value.path(), "rb") as file:
        return corner("," + base64.b64encode(file.read()).decode())


@pytest.fixture
def designer(page, live_server):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(live_server.url + "/designer/")
    page.get_by_role("button", name="Start Designing").click()
    expect(page.locator("#stage canvas")).to_be_visible()
    yield page
    assert errors == []


def test_backyard_is_on_screen_but_not_in_pictures_or_print(designer):
    page = designer
    assert on_screen(page) != PLAIN
    assert saved_picture(page) == PLAIN
    assert on_screen(page) != PLAIN  # taking a picture leaves the screen alone

    page.evaluate("dispatchEvent(new Event('beforeprint'))")
    assert on_screen(page) == PLAIN
    page.evaluate("dispatchEvent(new Event('afterprint'))")
    assert on_screen(page) != PLAIN


def test_background_choices_are_remembered(designer):
    page = designer
    page.get_by_role("button", name="Background").click()
    choice = page.locator("#sceneryChoice")
    seen = set()
    for name in ["fenced", "country", "woods", "fall"]:
        choice.select_option(name)
        page.wait_for_timeout(300)
        seen.add(page.locator("#stage canvas").evaluate("el => el.toDataURL()"))
    assert len(seen) == 4

    pictures = page.get_by_label("Include in pictures and PDFs")
    expect(pictures).not_to_be_checked()
    pictures.check()
    assert saved_picture(page) != PLAIN

    choice.select_option("none")
    expect(pictures).to_be_disabled()
    assert on_screen(page) == PLAIN
    page.reload()
    expect(page.locator("#stage canvas")).to_be_visible()
    assert on_screen(page) == PLAIN


def test_report_pictures_are_plain(designer):
    page = designer
    corners = page.evaluate(
        """async () => {
            const { ShedViewer } = await import(document.querySelector('link[href*="shed.js"]').href);
            const { Backdrop } = await import(document.querySelector('link[href*="backdrops.js"]').href);
            const { DEFAULT_DESIGN, modelConfigOf } = await import(new URL('model-config.js', document.querySelector('link[href*="shed.js"]').href));
            const box = document.body.appendChild(document.createElement('div'));
            box.style.cssText = 'width:300px;height:200px';
            const viewer = new ShedViewer(box);
            viewer.setDesign(modelConfigOf(DEFAULT_DESIGN), true);
            const bare = viewer.snapshot();
            viewer.setBackdrop(new Backdrop('fenced'));
            const plain = viewer.snapshot();
            viewer.backdropInPictures = true;
            return { same: bare === plain, differs: viewer.snapshot() !== plain };
        }"""
    )
    # The same picture to the pixel: a backdrop changes nothing about the shed itself.
    assert corners == {"same": True, "differs": True}


def test_shipping_yard_on_load_review(review):  # noqa: F811
    page = review
    page.locator("#load-real-comparison table").wait_for()
    canvas = "#load-real-view canvas"
    plain = (243, 246, 248)
    yard = page.get_by_label("Shipping yard")
    expect(yard).to_be_checked()
    assert on_screen(page, canvas) != plain
    page.evaluate("dispatchEvent(new Event('beforeprint'))")
    assert on_screen(page, canvas) == plain
    page.evaluate("dispatchEvent(new Event('afterprint'))")
    assert on_screen(page, canvas) != plain
    # The flat views are for measuring, so they stay plain.
    page.locator("#load-view-side").click()
    assert on_screen(page, canvas) == plain
    page.locator("#load-view-reset").click()
    assert on_screen(page, canvas) != plain
    yard.uncheck()
    assert on_screen(page, canvas) == plain
    page.reload()
    page.locator("#load-real-comparison table").wait_for()
    expect(yard).not_to_be_checked()
    assert on_screen(page, canvas) == plain
    page.get_by_role("button", name="Schematic").click()
    expect(yard).to_be_hidden()


def test_site_prep_backyard(page, live_server):
    session = designer_session_cookie("site-prep-yard", staff=True)
    page.context.add_cookies(
        [{"name": "sessionid", "value": session, "url": live_server.url}]
    )
    page.goto(f"{live_server.url}/pos/site-prep/")
    stage = page.locator("#stage")
    yard = page.get_by_label("Show backyard")
    expect(yard).to_be_checked()
    expect(stage).to_have_class("scenic")
    page.evaluate("dispatchEvent(new Event('beforeprint'))")
    expect(stage).not_to_have_class("scenic")
    page.evaluate("dispatchEvent(new Event('afterprint'))")
    expect(stage).to_have_class("scenic")
    yard.uncheck()
    expect(stage).not_to_have_class("scenic")
    page.reload()
    expect(yard).not_to_be_checked()


def test_pictures_with_a_backdrop_fit_the_email_limit(browser, live_server):
    context = browser.new_context(
        device_scale_factor=2,
        viewport={"width": 1920, "height": 1080},
        accept_downloads=True,
    )
    page = context.new_page()
    page.goto(live_server.url + "/designer/")
    page.get_by_role("button", name="Start Designing").click()
    page.get_by_role("button", name="Background").click()
    page.locator("#sceneryChoice").select_option("fall")
    page.get_by_label("Include in pictures and PDFs").check()
    with page.expect_download() as download:
        page.get_by_label("Download image").click()
    with open(download.value.path(), "rb") as file:
        size = len(file.read())
    context.close()
    assert size < 6 * 1024 * 1024

"""Clipboard Lookup in a real browser, with and without clipboard access (#708)."""

from datetime import date

import pytest
from playwright.sync_api import expect, sync_playwright

from .designer_helpers import designer_session_cookie
from .test_designer_import import in_database

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]

MEMO = "Load 2027-3, Est. Arrival 2/15"
# Plain HTTP on a name other than localhost, as on the store network. Browsers do not
# treat it as secure, so they leave navigator.clipboard out.
HTTP_HOST = "crosscut.test"


def make_records():
    from inventory.models import Shed, TruckLoad

    load = TruckLoad.objects.create(
        year=2027, load_number=3, pickup_date=date(2027, 2, 10)
    )
    for serial, customer in (
        ("LS274001", "BUYER01"),
        ("LS274002", "BUYER02"),
        ("LS274003", "BUYER02"),
    ):
        Shed.objects.create(
            serial=serial,
            customer_code=customer,
            width="10",
            length="12",
            style=Shed.Style.CAPE_COD,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.DUAL_BLACK,
            status=Shed.Status.ORDERED,
            load=load,
        )


@pytest.fixture
def chromium():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            args=[
                f"--host-resolver-rules=MAP {HTTP_HOST} 127.0.0.1",
                "--no-proxy-server",
            ]
        )
        yield browser
        browser.close()


@pytest.fixture
def open_page(chromium, live_server, settings):
    settings.ALLOWED_HOSTS = [*settings.ALLOWED_HOSTS, HTTP_HOST]
    in_database(make_records)
    session = designer_session_cookie("seller")

    def open_page(*, permissions=(), secure=True, init_script="", path="/inventory/"):
        url = live_server.url
        if not secure:
            url = f"http://{HTTP_HOST}:{url.rsplit(':', 1)[1]}"
        context = chromium.new_context(viewport={"width": 1440, "height": 900})
        context.grant_permissions(list(permissions), origin=url)
        context.add_cookies([{"name": "sessionid", "value": session, "url": url}])
        if init_script:
            context.add_init_script(init_script)
        page = context.new_page()
        page.goto(url + path)
        assert page.evaluate("window.isSecureContext") is secure
        return page

    return open_page


READ_WRITE = ("clipboard-read", "clipboard-write")


def lookup_button(page):
    return page.get_by_role("button", name="Clipboard Lookup")


def output(page):
    return page.get_by_role("textbox", name="Text to paste")


def set_clipboard(page, text):
    page.evaluate("text => navigator.clipboard.writeText(text)", text)


def get_clipboard(page):
    return page.evaluate("navigator.clipboard.readText()")


def count_requests(page):
    requests = []
    page.on(
        "request",
        lambda request: (
            requests.append(request.post_data)
            if "clipboard-lookup/" in request.url
            else None
        ),
    )
    return requests


def test_direct_clipboard_access(open_page):
    page = open_page(permissions=READ_WRITE)
    set_clipboard(page, " ls274001\n")
    lookup_button(page).click()

    expect(output(page)).to_have_value(MEMO)
    expect(page.get_by_role("link", name="LS274001")).to_be_visible()
    # Looking up leaves the clipboard alone. Copy is the only thing that changes it.
    assert get_clipboard(page) == " ls274001\n"
    expect(page.get_by_role("button", name="Copy", exact=True)).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.get_by_text("Copied.")).to_be_visible()
    assert get_clipboard(page) == MEMO

    page.get_by_label("Text to paste").first.select_option("Customer ID only")
    page.get_by_role("button", name="Copy", exact=True).click()
    expect(page.get_by_text("Copied.")).to_be_visible()
    assert get_clipboard(page) == "BUYER01"

    # The format is kept for next time, and closing clears the old result.
    set_clipboard(page, "LS274002")
    page.keyboard.press("Escape")
    expect(page.locator("#clipboard-lookup-modal")).to_be_hidden()
    expect(output(page)).to_have_count(0)
    lookup_button(page).click()
    expect(output(page)).to_have_value("BUYER02")


def test_ambiguous_match_waits_for_a_choice(open_page):
    page = open_page(permissions=READ_WRITE)
    set_clipboard(page, "BUYER02")
    lookup_button(page).click()

    expect(page.get_by_text("2 records match BUYER02.")).to_be_visible()
    expect(output(page)).to_have_count(0)
    page.get_by_role("button", name="LS274002").click()
    expect(output(page)).to_have_value(MEMO)
    expect(page.get_by_role("link", name="LS274002")).to_be_visible()
    page.get_by_role("button", name="Back to all matches").click()
    expect(page.get_by_role("button", name="LS274003")).to_be_visible()
    assert get_clipboard(page) == "BUYER02"


@pytest.mark.parametrize(
    "text",
    ["Dear customer, your shed is ready", "https://example.com/a", "a@b.com", "x" * 90],
)
def test_unrelated_clipboard_text_is_never_sent(open_page, text):
    page = open_page(permissions=READ_WRITE)
    requests = count_requests(page)
    set_clipboard(page, text)
    lookup_button(page).click()

    expect(page.get_by_text("does not hold a single identifier")).to_be_visible()
    field = page.locator("#clipboard-lookup-input")
    expect(field).to_have_value("")
    expect(field).to_be_focused()
    assert requests == []


def test_refused_read_falls_back_to_pasting(open_page):
    page = open_page(
        init_script="""
          navigator.clipboard.readText = () =>
            Promise.reject(new DOMException('no', 'NotAllowedError'));
          navigator.clipboard.writeText = navigator.clipboard.readText;
        """
    )
    lookup_button(page).click()
    expect(page.get_by_text("did not allow reading the clipboard")).to_be_visible()
    page.locator("#clipboard-lookup-input").fill("LS274001")
    page.keyboard.press("Enter")
    expect(output(page)).to_have_value(MEMO)

    # Writing is refused too, and so is the older way: the text is left selected.
    page.evaluate("document.execCommand = () => false")
    page.get_by_role("button", name="Copy", exact=True).click()
    expect(page.get_by_text("press Ctrl+C (Cmd+C on Mac).")).to_be_visible()
    assert page.evaluate("getSelection().toString()") == MEMO


def test_plain_http_paste_lookup_and_copy(open_page):
    """The whole job by keyboard on the kind of address the store uses today."""
    page = open_page(secure=False)
    assert page.evaluate("navigator.clipboard === undefined")
    # Put an identifier on the clipboard the way another program would.
    page.evaluate(
        """() => {
      const box = document.body.appendChild(document.createElement('textarea'));
      box.value = '2027 load #3';
      box.select();
      document.execCommand('copy');
      box.remove();
    }"""
    )
    lookup_button(page).focus()
    page.keyboard.press("Enter")
    expect(page.get_by_text("Press Ctrl+V (Cmd+V on Mac)")).to_be_visible()
    field = page.locator("#clipboard-lookup-input")
    expect(field).to_be_focused()
    page.keyboard.press("ControlOrMeta+v")
    expect(field).to_have_value("2027 load #3")
    page.keyboard.press("Enter")
    expect(output(page)).to_have_value(MEMO)
    expect(page.get_by_role("link", name="LS274003")).to_be_visible()

    page.keyboard.press("Enter")
    expect(page.get_by_text("Copied.")).to_be_visible()
    field.fill("")
    page.keyboard.press("ControlOrMeta+v")
    expect(field).to_have_value(MEMO)


def test_slow_clipboard_read_does_not_replace_typing(open_page):
    page = open_page(
        init_script="""
          navigator.clipboard.readText = () =>
            new Promise((resolve) => { window.finishRead = resolve; });
        """
    )
    requests = count_requests(page)
    lookup_button(page).click()
    field = page.locator("#clipboard-lookup-input")
    expect(field).to_be_focused()
    field.press_sequentially("LS274002")
    page.evaluate("finishRead('LS274001')")
    expect(field).to_have_value("LS274002")
    assert requests == []


def test_problems_are_told_apart(open_page):
    page = open_page(secure=False)
    requests = count_requests(page)
    lookup_button(page).click()
    field = page.locator("#clipboard-lookup-input")
    alert = page.locator("#clipboard-lookup-result").get_by_role("alert")
    expect(field).to_be_focused()

    page.keyboard.press("Enter")
    expect(alert).to_contain_text("Nothing to look up")
    field.fill("---")
    page.keyboard.press("Enter")
    expect(alert).to_contain_text("does not look like one identifier")
    assert requests == []

    field.fill("LS999999")
    page.keyboard.press("Enter")
    expect(alert).to_contain_text("No record you can view matches LS999999")

    address = "**/clipboard-lookup/"
    page.route(address, lambda route: route.fulfill(status=500, body="oops"))
    page.keyboard.press("Enter")
    expect(alert).to_contain_text("could not complete the lookup")
    page.unroute(address)
    page.route(address, lambda route: route.abort())
    page.keyboard.press("Enter")
    expect(alert).to_contain_text("Could not reach CrossCut")
    page.unroute(address)

    page.context.clear_cookies(name="sessionid")
    page.keyboard.press("Enter")
    expect(alert).to_contain_text("You may be signed out")


def test_phone_layout_fits(open_page, tmp_path):
    page = open_page(secure=False)
    page.set_viewport_size({"width": 390, "height": 800})
    page.get_by_role("button", name="Toggle navigation").click()
    lookup_button(page).click()
    page.locator("#clipboard-lookup-input").fill("LS274001")
    page.keyboard.press("Enter")
    expect(output(page)).to_have_value(MEMO)
    body = page.locator("#clipboard-lookup-modal .modal-body")
    assert body.evaluate("e => e.scrollWidth <= e.clientWidth")
    page.screenshot(path=str(tmp_path / "clipboard-lookup-phone.png"))


def test_navbar_fits_a_laptop_with_every_menu(open_page):
    def add_management():
        from django.contrib.auth.models import Group, User

        user = User.objects.get(username="seller")
        user.first_name = "Salesperson"
        user.save()
        for name in ("Management", "Admin"):
            user.groups.add(Group.objects.get_or_create(name=name)[0])

    page = open_page()
    in_database(add_management)
    page.reload()
    navbar = page.locator("nav.navbar").first
    for width in (1600, 1366, 1280, 1100, 1000):
        page.set_viewport_size({"width": width, "height": 800})
        assert navbar.evaluate("e => e.scrollWidth <= e.clientWidth"), width
        assert navbar.evaluate("e => e.offsetHeight") <= 160, width

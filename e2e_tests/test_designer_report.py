"""Download the PDF report from the Designer's Details tab."""

import base64
import json
from io import BytesIO

import pytest
from PIL import ImageChops
from pypdf import PdfReader

from .designer_helpers import designer_session_cookie
from .test_designer_import import in_database, source_shed

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def sign_in(page, live_server):
    from django.contrib.auth.models import Group, User

    session = designer_session_cookie("report-staff")
    in_database(
        lambda: User.objects.get(username="report-staff").groups.add(
            Group.objects.create(name="Sales")
        )
    )
    page.context.add_cookies(
        [{"name": "sessionid", "value": session, "url": live_server.url}]
    )


def test_download_report(page, live_server, tmp_path):
    sign_in(page, live_server)
    state = {"style": "a-frame", "width": 10, "length": 16}
    shared = base64.b64encode(json.dumps(state).encode()).decode()
    page.goto(f"{live_server.url}/designer/#d={shared}")
    page.get_by_role("button", name="Start Designing").click()
    page.locator("#sections .acc-head", has_text="Details").click()
    page.get_by_role("button", name="Download PDF report").click()
    page.get_by_label("Customer ID").fill("CUST-9")
    page.get_by_label("Serial number").fill("LS123")
    with page.expect_download() as download:
        page.get_by_role("button", name="Download PDF", exact=True).click()
    path = tmp_path / "report.pdf"
    download.value.save_as(path)
    first, second = PdfReader(BytesIO(path.read_bytes())).pages
    assert len(first.images) >= 1
    assert "CUST-9" in first.extract_text() and "10" in second.extract_text()
    # Keep a copy so the pages can be looked at.
    (tmp_path.parent / "report-copy.pdf").write_bytes(path.read_bytes())


def test_download_customer_sheet(page, live_server, tmp_path):
    sign_in(page, live_server)
    window = {"type": "win24x36", "windowTrim": True, "shutters": True}
    state = {
        "style": "a-frame",
        "width": 10,
        "length": 16,
        "notes": "For the back yard",
        "windowOptionsVersion": 2,
        "walls": {
            "front": [
                {"type": "double5", "x": 0},
                {**window, "x": -5},
                {**window, "x": 5},
            ],
            "back": [],
            "left": [],
            "right": [],
        },
    }
    shared = base64.b64encode(json.dumps(state).encode()).decode()
    page.goto(f"{live_server.url}/designer/#d={shared}")
    page.get_by_role("button", name="Start Designing").click()
    canvas = page.locator("#stage canvas")
    canvas.wait_for()
    size = "el => [el.width, el.height]"
    before = canvas.evaluate(size)
    page.locator("#sections .acc-head", has_text="Details").click()
    page.get_by_role("button", name="Customer Sheet").click()
    assert page.get_by_label("Notes to print").input_value() == "For the back yard"
    page.get_by_label("Customer name").fill("Sam Buyer")
    with page.expect_download() as download:
        page.get_by_role("button", name="Download PDF", exact=True).click()
    path = tmp_path / "sheet.pdf"
    download.value.save_as(path)
    (sheet,) = PdfReader(BytesIO(path.read_bytes())).pages
    text = sheet.extract_text()
    for expected in (
        "Sam Buyer",
        "For the back yard",
        "Trim Color",
        "Door Color",
        "Shutter Color",
    ):
        assert expected in text
    # The viewer goes back to its own size after the picture is taken.
    assert canvas.evaluate(size) == before
    (tmp_path.parent / "sheet-copy.pdf").write_bytes(path.read_bytes())


def test_customer_sheet_leaves_out_internal_notes(page, live_server, tmp_path):
    def add_notes():
        from inventory.models import Shed, ShedOptionAssignment

        Shed.objects.filter(pk=pk).update(notes="INTERNAL shed note")
        ShedOptionAssignment.objects.filter(shed_id=pk).update(
            note="INTERNAL option note"
        )

    sign_in(page, live_server)
    pk = source_shed()
    in_database(add_notes)
    page.goto(f"{live_server.url}/inventory/sheds/{pk}/designer/")
    page.get_by_role("button", name="Accept placement").click()
    page.locator("#stage canvas").wait_for()
    page.locator("#sections .acc-head", has_text="Details").click()
    assert "INTERNAL option note" in page.locator("#sections .spec").inner_text()
    page.get_by_role("button", name="Customer Sheet").click()
    assert page.get_by_label("Notes to print").input_value() == ""
    with page.expect_download() as download:
        page.get_by_role("button", name="Download PDF", exact=True).click()
    path = tmp_path / "sheet.pdf"
    download.value.save_as(path)
    (sheet,) = PdfReader(BytesIO(path.read_bytes())).pages
    text = sheet.extract_text()
    assert "18x27 Window × 3" in text and "LS613001" in text
    assert "INTERNAL" not in text
    # The Doors section is open, but its green wall highlight must not print.
    picture = max(
        (item.image.convert("RGB") for item in sheet.images if "png" not in item.name),
        key=lambda image: image.width * image.height,
    )
    red, green, _ = picture.resize((200, 100)).split()
    assert ImageChops.subtract(green, red).getextrema()[1] < 25

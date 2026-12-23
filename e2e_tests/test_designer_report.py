"""Download the PDF report from the Designer's Details tab."""

import base64
import json
from io import BytesIO

import pytest
from pypdf import PdfReader

from .designer_helpers import designer_session_cookie
from .test_designer_import import in_database

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def test_download_report(page, live_server, tmp_path):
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

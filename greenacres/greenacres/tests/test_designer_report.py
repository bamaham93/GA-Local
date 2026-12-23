import json
from io import BytesIO

import pytest
from django.contrib.auth.models import Group, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from inventory.models import Shed
from PIL import Image
from pypdf import PdfReader

pytestmark = pytest.mark.django_db


def png(name="view.png"):
    buffer = BytesIO()
    Image.new("RGB", (400, 300), "white").save(buffer, "PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


@pytest.fixture
def staff(client):
    user = User.objects.create_user("reporter")
    user.groups.add(Group.objects.create(name="Sales"))
    client.force_login(user)
    return user


def form(**changes):
    return {
        "view_3d": png(),
        "view_top": png(),
        "details": json.dumps([["Style", "A-Frame"], ["Front", "<5' door> & window"]]),
        "notes": "Call first",
        "serial": "LS123",
        "customer_id": "CUST-9",
    } | changes


def test_two_page_report(client, staff):
    response = client.post(reverse("designer-report"), form())
    assert response.status_code == 200
    assert "shed-report-LS123.pdf" in response["Content-Disposition"]
    first, second = PdfReader(BytesIO(response.content)).pages
    assert len(first.images) >= 1
    for page in (first, second):
        assert "CUST-9" in page.extract_text() and "LS123" in page.extract_text()
    text = second.extract_text()
    assert "A-Frame" in text and "<5' door> & window" in text and "Call first" in text


@pytest.mark.parametrize(
    "changes",
    [
        {"details": "nope"},
        {"view_top": SimpleUploadedFile("x.png", b"not a png")},
        {"view_3d": SimpleUploadedFile("x.png", b"\x89PNG\r\n\x1a\nbroken")},
        {"serial": "x" * 41},
    ],
)
def test_bad_input(client, staff, changes):
    assert client.post(reverse("designer-report"), form(**changes)).status_code == 400


def test_requires_crosscut_access(client):
    assert client.post(reverse("designer-report"), form()).status_code == 302
    client.force_login(User.objects.create_user("outsider"))
    assert client.post(reverse("designer-report"), form()).status_code == 403


def test_button_is_only_offered_to_crosscut_staff(client):
    assert "data-report-url" not in client.get("/designer/").content.decode()


def test_blank_customer_id_comes_from_the_shed(client, staff):
    Shed.objects.create(serial="LS123", customer_code="smith42")
    response = client.post(reverse("designer-report"), form(customer_id=""))
    assert "SMITH42" in PdfReader(BytesIO(response.content)).pages[0].extract_text()


def test_row_taller_than_a_page_splits(client, staff):
    value = "One feature\n" * 330 + "LAST"
    details = json.dumps([["Imported Options", value]])
    response = client.post(reverse("designer-report"), form(details=details))
    assert response.status_code == 200
    pages = PdfReader(BytesIO(response.content)).pages
    assert len(pages) > 2 and "LAST" in pages[-1].extract_text()

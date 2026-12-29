import json
from io import BytesIO

import pytest
from django.contrib.auth.models import Group, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image
from pypdf import PdfReader

pytestmark = pytest.mark.django_db

ROWS = [
    ["Style", "A-Frame"],
    ["Size", "10' × 16'"],
    ["Siding", "Painted Smooth Panel"],
    ["Siding Color", "Light Gray"],
    ["Roofing", "Metal"],
    ["Front Wall", "<5' door> & window"],
    ["Interior", "4′ Loft"],
    ["Something New", "kept"],
]


def png():
    buffer = BytesIO()
    Image.new("RGB", (400, 300), "white").save(buffer, "PNG")
    return SimpleUploadedFile("view.png", buffer.getvalue(), content_type="image/png")


@pytest.fixture
def staff(client):
    user = User.objects.create_user("seller", first_name="Pat", last_name="Seller")
    user.groups.add(Group.objects.create(name="Sales"))
    client.force_login(user)
    return user


def form(**changes):
    return {
        "view_3d": png(),
        "view_top": png(),
        "details": json.dumps(ROWS),
        "notes": "Behind the garage",
        "customer": "Sam O'Neil",
    } | changes


def text_of(response):
    assert response.status_code == 200, response.content
    (page,) = PdfReader(BytesIO(response.content)).pages
    assert len(page.images) >= 2
    return " ".join(page.extract_text().split())


def test_one_page_with_every_row(client, staff):
    response = client.post(reverse("designer-sheet"), form())
    assert "shed-design-Sam-O-Neil.pdf" in response["Content-Disposition"]
    text = text_of(response)
    for label, value in ROWS:
        assert label in text and value.replace("′", "'") in text
    for expected in ("160 sq ft", "Behind the garage", "Sam O'Neil", "Pat Seller"):
        assert expected in text
    assert "not a quote" in text


def test_long_design_still_fits_one_page(client, staff):
    rows = ROWS + [["Imported Options", "; ".join(["Workbench 4' section"] * 30)]]
    text = text_of(
        client.post(
            reverse("designer-sheet"),
            form(details=json.dumps(rows), notes="word " * 119 + "LAST"),
        )
    )
    assert "LAST" in text


def test_too_much_detail_is_refused_not_cut(client, staff):
    rows = ROWS + [["Imported Options", "One feature\n" * 300]]
    response = client.post(reverse("designer-sheet"), form(details=json.dumps(rows)))
    assert response.status_code == 400
    assert "too much detail" in response.json()["error"]


@pytest.mark.parametrize(
    "changes",
    [
        {"details": "nope"},
        {"view_top": SimpleUploadedFile("x.png", b"not a png")},
        {"view_3d": SimpleUploadedFile("x.png", b"\x89PNG\r\n\x1a\nbroken")},
        {"customer": "x" * 81},
        {"notes": "x" * 601},
    ],
)
def test_bad_input(client, staff, changes):
    assert client.post(reverse("designer-sheet"), form(**changes)).status_code == 400


def test_requires_crosscut_access(client):
    assert client.post(reverse("designer-sheet"), form()).status_code == 302
    client.force_login(User.objects.create_user("outsider"))
    assert client.post(reverse("designer-sheet"), form()).status_code == 403

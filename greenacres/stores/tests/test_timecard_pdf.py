import json
from io import BytesIO

import pytest
from django.contrib.auth.models import Group, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image
from pypdf import PdfReader
from reportlab.pdfgen.canvas import Canvas

from stores.models import TimeCardBatch, TimeCardReport

pytestmark = [pytest.mark.django_db, pytest.mark.fast]


def sample():
    data = BytesIO()
    c = Canvas(data, pagesize=(612, 792))
    for number, baseline in enumerate((420, 235), 1):
        c.setFont("Times-Roman", 9)
        c.drawString(20, 720, "Manager: Test")
        if number == 1:
            c.drawString(20, 670, "EMP001")
            c.drawString(100, 670, "Person One")
        else:
            c.drawString(20, 670, "Person Two")
            c.drawString(160, 670, "EMP002")
        for x, label in zip(
            (25, 126, 226, 328, 430, 540),
            ("Date", "Start Time", "Stop Time", "Start Time", "Stop Time", "Hours"),
        ):
            c.drawString(x, 654, label)
        c.drawString(25, 640, "8/24/2026 Monday")
        if number == 1:
            c.drawString(126, 640, "8:15:00AM")
        c.drawString(226, 640, "1:00:00PM")
        c.drawString(540, 640, "4.75")
        c.drawString(215, baseline, "Manager Signature:_____________________________")
        c.showPage()
    c.save()
    return data.getvalue()


@pytest.fixture
def review(client):
    user = User.objects.create_user("pdf-manager")
    user.groups.add(Group.objects.get_or_create(name="Management")[0])
    client.force_login(user)
    url = reverse("management:time_card_hours")
    response = client.post(
        url,
        dict(action="import_pdf", pdf_file=SimpleUploadedFile("example.pdf", sample())),
    )
    assert b"Sign &amp; export PDF" in response.content
    batch = TimeCardBatch.objects.get(source_filename="example.pdf")
    return url, batch


def test_correct_punch_and_sign_multiple_pages(client, review):
    url, batch = review
    first, second = batch.entries.all()
    assert (first.employee.employee_code, first.employee_name) == (
        "EMP001",
        "Person One",
    )
    assert (second.employee.employee_code, second.employee_name) == (
        "EMP002",
        "Person Two",
    )
    assert second.start_1 == "" and second.end_1 == "1:00 PM"
    first.start_1 = "8:30 AM"
    first.save()
    second.start_1 = "7:00 AM"
    second.start_2 = "2 PM"
    second.end_2 = "4 PM"
    second.save()
    ink = BytesIO()
    Image.new("RGBA", (100, 30), "black").save(ink, "PNG")
    response = client.post(
        url,
        dict(
            action="export_pdf",
            batch_id=batch.pk,
            placements=json.dumps([[0, 0, 0, 100], [1, 4, 6, 100]]),
            signature=SimpleUploadedFile("ink.png", ink.getvalue()),
        ),
    )
    assert response.status_code == 200
    assert "attachment" in response["Content-Disposition"]
    a, b = PdfReader(BytesIO(response.content)).pages
    assert "8:30:00AM" in a.extract_text() and "8:15:00AM" not in a.extract_text()
    assert "4.75" in a.extract_text()
    assert all(
        t in b.extract_text()
        for t in ["7:00:00AM", "1:00:00PM", "2:00:00PM", "4:00:00PM"]
    )
    for page, expected in [(a, 420), (b, 235 - 6)]:
        assert len(page.images) == 1
        boxes = [
            args
            for args, op in page.get_contents().operations
            if op == b"cm" and args[0] == 100
        ]
        assert len(boxes) == 1
        assert abs(boxes[0][5] + 15 - expected) < 3
    assert (
        "8:15:00AM" in PdfReader(BytesIO(batch.report.original)).pages[0].extract_text()
    )


def test_invalid_signature_or_mismatched_rows_fail_closed(client, review):
    url, batch = review
    payload = dict(action="export_pdf", batch_id=batch.pk)
    assert (
        client.post(url, {**payload, "placements": "[[0,1,1,120]]"}).status_code == 400
    )
    entry = batch.entries.first()
    entry.start_1 = "25:70"
    entry.save()
    assert client.post(url, payload).status_code == 400
    entry.delete()
    assert client.post(url, payload).status_code == 400
    client.post(url, dict(action="clear_batch", batch_id=batch.pk))
    assert not TimeCardReport.objects.exists()


def test_export_is_management_only(client, review):
    url, batch = review
    client.force_login(User.objects.create_user("regular-pdf"))
    assert (
        client.post(url, dict(action="export_pdf", batch_id=batch.pk)).status_code
        == 403
    )

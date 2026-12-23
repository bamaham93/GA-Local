from unittest.mock import patch

import pytest
from django.contrib.auth.models import User
from django.core.files.base import ContentFile
from django.test import Client
from django.urls import reverse
from inventory.models import BuildsheetLayout

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    return tmp_path


@pytest.fixture
def staff(client):
    user = User.objects.create_user("copier", is_staff=True)
    client.force_login(user)
    return user


@pytest.fixture
def source():
    layout = BuildsheetLayout(
        name="Test 2026",
        description="Current",
        is_default=True,
        layout_data={"spot": {"type": "box", "x": 1, "y": 2, "bold": True}},
    )
    layout.background_pdf.save("sheet.pdf", ContentFile(b"%PDF-original"), save=False)
    layout.save()
    return layout


def url(layout):
    return reverse("duplicate_native_buildsheet", args=[layout.pk])


def test_get_shows_form_without_creating(client, staff, source):
    response = client.get(url(source))
    assert response.status_code == 200
    assert 'value="Copy of Test 2026"' in response.content.decode()
    assert BuildsheetLayout.objects.count() == 1


def test_copy_is_complete_and_independent(client, staff, source):
    response = client.post(url(source), {"name": "Test 2027", "description": "Next"})
    copy = BuildsheetLayout.objects.get(name="Test 2027")
    assert response.url == reverse("buildsheet_layout_editor", args=[copy.pk])
    assert copy.layout_data == source.layout_data
    assert (copy.description, copy.created_by, copy.is_default) == (
        "Next",
        staff,
        False,
    )
    assert copy.background_pdf.name != source.background_pdf.name
    assert str(source.pk) in copy.audit_logs.get().note
    source.background_pdf.delete()
    with copy.background_pdf.open("rb") as content:
        assert content.read() == b"%PDF-original"
    source.refresh_from_db()
    assert source.is_default


@pytest.mark.parametrize("name", ["test 2026", "x" * 101])
def test_bad_names_create_nothing(client, staff, source, name):
    assert client.post(url(source), {"name": name}).status_code == 400
    assert BuildsheetLayout.objects.count() == 1


def test_repeat_submission_makes_one_copy(client, staff, source):
    client.post(url(source), {"name": "Test 2027"})
    assert client.post(url(source), {"name": "Test 2027"}).status_code == 400
    assert BuildsheetLayout.objects.count() == 2


def test_missing_background_leaves_no_partial_record(client, staff, source, media):
    source.background_pdf.storage.delete(source.background_pdf.name)
    response = client.post(url(source), {"name": "Test 2027"})
    assert response.status_code == 400
    assert "Nothing was created" in response.content.decode()
    assert BuildsheetLayout.objects.count() == 1


def test_database_failure_removes_copied_file(staff, client, source, media):
    before = set(media.rglob("*.pdf"))
    target = "inventory.buildsheet_copy.BuildsheetLayoutAuditLog.objects.create"
    with patch(target, side_effect=RuntimeError("boom")), pytest.raises(RuntimeError):
        client.post(url(source), {"name": "Test 2027"})
    assert set(media.rglob("*.pdf")) == before
    assert BuildsheetLayout.objects.count() == 1


def test_nonstaff_and_missing_csrf_are_rejected(client, source):
    client.force_login(User.objects.create_user("regular"))
    assert client.get(url(source)).status_code == 403
    assert client.post(url(source)).status_code == 403
    strict = Client(enforce_csrf_checks=True)
    strict.force_login(User.objects.create_user("boss", is_staff=True))
    assert strict.post(url(source), {"name": "Test 2027"}).status_code == 403
    assert BuildsheetLayout.objects.count() == 1

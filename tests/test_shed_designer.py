import json

import pytest
from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, override_settings
from django.urls import reverse

PNG = b"\x89PNG\r\n\x1a\n" + b"test-image-data"
VALID_DETAILS = [
    ["Style", "A-Frame"],
    ["Size", "10' × 16'"],
    ["Roofing", "Shingles"],
]


def _uploaded_image():
    return SimpleUploadedFile(
        "shed-design.png",
        PNG,
        content_type="image/png",
    )


def _clear_test_mailbox():
    mail.get_connection()
    mail.outbox.clear()


@pytest.mark.django_db
@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    DEFAULT_FROM_EMAIL="crosscut@greenacres.info",
)
def test_save_design_emails_sales_only_with_image_and_details(client):
    cache.clear()
    response = client.post(
        reverse("designer-submit"),
        {
            "action": "save",
            "name": "Test Customer",
            "email": "customer@example.com",
            "details": json.dumps(VALID_DETAILS),
            "notes": "Please call after 3.",
            "image": _uploaded_image(),
        },
    )

    assert response.status_code == 200
    assert len(mail.outbox) == 1
    message = mail.outbox[0]
    assert message.to == ["marietta-sales@greenacres.info"]
    assert message.reply_to == ["customer@example.com"]
    assert message.attachments == [("shed-design.png", PNG, "image/png")]
    assert "Style: A-Frame" in message.body
    assert "Please call after 3." in message.body
    assert message.alternatives[0][1] == "text/html"
    assert "A-Frame" in message.alternatives[0][0]


@pytest.mark.django_db
@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    DEFAULT_FROM_EMAIL="crosscut@greenacres.info",
)
def test_quote_request_emails_customer_and_sales(client):
    cache.clear()
    response = client.post(
        reverse("designer-submit"),
        {
            "action": "quote",
            "name": "Test Customer",
            "email": "customer@example.com",
            "details": json.dumps(VALID_DETAILS),
            "notes": "",
            "image": _uploaded_image(),
        },
    )

    assert response.status_code == 200
    assert len(mail.outbox) == 1
    assert set(mail.outbox[0].to) == {
        "customer@example.com",
        "marietta-sales@greenacres.info",
    }
    assert mail.outbox[0].attachments[0] == ("shed-design.png", PNG, "image/png")


@pytest.mark.django_db
@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    DEFAULT_FROM_EMAIL="crosscut@greenacres.info",
)
def test_invalid_email_is_rejected_without_sending(client):
    cache.clear()
    response = client.post(
        reverse("designer-submit"),
        {
            "action": "quote",
            "email": "not-an-email",
            "details": json.dumps(VALID_DETAILS),
            "image": _uploaded_image(),
        },
    )

    assert response.status_code == 400
    assert mail.outbox == []


@pytest.mark.django_db
def test_designer_sets_csrf_cookie_for_submission():
    client = Client(enforce_csrf_checks=True)
    response = client.get(reverse("shed-designer"))
    assert response.status_code == 200
    assert "csrftoken" in response.cookies
    blocked = client.post(
        reverse("designer-submit"),
        {"action": "save"},
    )
    assert blocked.status_code == 403

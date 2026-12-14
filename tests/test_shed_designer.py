import json
import smtplib
from unittest.mock import Mock

import pytest
from accounts import models as account_models
from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.mail.backends import smtp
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


@pytest.fixture
def gmail_smtp(settings, monkeypatch):
    settings.EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    settings.EMAIL_HOST = "smtp.gmail.com"
    settings.EMAIL_PORT = 587
    settings.EMAIL_USE_TLS = True
    settings.EMAIL_USE_SSL = False
    settings.EMAIL_HOST_USER = ""
    settings.EMAIL_HOST_PASSWORD = ""
    settings.DEFAULT_FROM_EMAIL = "webmaster@localhost"
    settings.CROSSCUT_CREDENTIAL_ENCRYPTION_KEY = (
        "SjGNDD-zJ0ACqHE-CuqvmVvXTkVEltzTnKdXVJOgvo0="
    )

    server = Mock()
    authenticated = False

    def login(username, password):
        nonlocal authenticated
        authenticated = True

    def sendmail(sender, recipients, message):
        if not authenticated:
            raise smtplib.SMTPSenderRefused(530, b"Authentication Required", sender)

    server.login.side_effect = login
    server.sendmail.side_effect = sendmail
    server_factory = Mock(return_value=server)
    monkeypatch.setattr(smtp.smtplib, "SMTP", server_factory)
    return server_factory, server


def _save_designer_smtp_credential(user, sender_email, *, use_globally=False):
    credential = account_models.UserEmailCredential(
        user=user, sender_email=sender_email, is_enabled=True
    )
    credential.set_app_password("abcdefghijklmnop")
    credential.save()
    if use_globally:
        smtp_settings = account_models.UserEmailCredentialSettings.load()
        smtp_settings.global_smtp_user = user
        smtp_settings.save()


def _post_designer_submission(client, action):
    cache.clear()
    return client.post(
        reverse("designer-submit"),
        {
            "action": action,
            "email": "customer@example.com",
            "details": json.dumps(VALID_DETAILS),
            "image": _uploaded_image(),
        },
    )


@pytest.mark.django_db
@pytest.mark.parametrize("action", ("save", "quote"))
def test_designer_gmail_authenticates_as_shared_sender(
    client, django_user_model, gmail_smtp, action
):
    _, server = gmail_smtp
    actor = django_user_model.objects.create_user(username="staff-user", is_staff=True)
    shared = django_user_model.objects.create_user(username="shared-mailbox")
    _save_designer_smtp_credential(actor, "private@example.com")
    _save_designer_smtp_credential(shared, "shared@example.com", use_globally=True)
    client.force_login(actor)

    response = _post_designer_submission(client, action)

    assert response.status_code == 200
    server.starttls.assert_called_once()
    server.login.assert_called_once_with("shared@example.com", "abcdefghijklmnop")
    assert server.method_calls[0][0] == "starttls"
    assert server.method_calls[1][0] == "login"
    server.sendmail.assert_called_once()
    sender, recipients, payload = server.sendmail.call_args.args
    assert sender == "shared@example.com"
    assert recipients == ["marietta-sales@greenacres.info"] + (
        ["customer@example.com"] if action == "quote" else []
    )
    assert b"Reply-To: customer@example.com" in payload
    assert b"shed-design.png" in payload


@pytest.mark.django_db
def test_designer_does_not_attempt_gmail_without_shared_credentials(
    client, django_user_model, gmail_smtp, settings, caplog
):
    server_factory, _ = gmail_smtp
    settings.EMAIL_HOST_USER = "incomplete@example.com"
    actor = django_user_model.objects.create_user(username="staff-user", is_staff=True)
    _save_designer_smtp_credential(actor, "private@example.com")
    client.force_login(actor)

    response = _post_designer_submission(client, "save")

    assert response.status_code == 503
    server_factory.assert_not_called()
    assert "shared SMTP credential" in caplog.text
    assert "private@example.com" not in caplog.text
    assert "incomplete@example.com" not in caplog.text
    assert "abcdefghijklmnop" not in caplog.text


@pytest.mark.django_db
@pytest.mark.parametrize("from_email", ("webmaster@localhost", "alias@example.com"))
def test_designer_keeps_configured_smtp_account_and_alias(
    client, django_user_model, gmail_smtp, settings, from_email
):
    _, server = gmail_smtp
    settings.EMAIL_HOST_USER = "configured@example.com"
    settings.EMAIL_HOST_PASSWORD = "test-only-environment-password"
    settings.DEFAULT_FROM_EMAIL = from_email
    shared = django_user_model.objects.create_user(username="shared-mailbox")
    _save_designer_smtp_credential(shared, "shared@example.com", use_globally=True)

    response = _post_designer_submission(client, "quote")

    assert response.status_code == 200
    server.login.assert_called_once_with(
        "configured@example.com", "test-only-environment-password"
    )
    assert server.sendmail.call_args.args[0] == (
        "configured@example.com" if from_email == "webmaster@localhost" else from_email
    )


@pytest.mark.django_db
def test_designer_reports_smtp_refusal_without_leaking_raw_reply(
    client, gmail_smtp, settings, caplog
):
    _, server = gmail_smtp
    settings.EMAIL_HOST_USER = "configured@example.com"
    settings.EMAIL_HOST_PASSWORD = "test-environment-password"
    server.sendmail.side_effect = smtplib.SMTPSenderRefused(
        530, b"raw-provider-detail", "configured@example.com"
    )

    response = _post_designer_submission(client, "save")

    assert response.status_code == 503
    assert response.json()["error"] == (
        "Email could not be sent right now. Please try again later."
    )
    assert "530" in caplog.text
    assert "raw-provider-detail" not in caplog.text
    assert "configured@example.com" not in caplog.text
    assert "test-environment-password" not in caplog.text


@pytest.mark.django_db
def test_designer_does_not_send_credentials_over_cleartext(
    client, gmail_smtp, settings, caplog
):
    server_factory, _ = gmail_smtp
    settings.EMAIL_USE_TLS = False
    settings.EMAIL_HOST_USER = "configured@example.com"
    settings.EMAIL_HOST_PASSWORD = "test-environment-password"

    response = _post_designer_submission(client, "save")

    assert response.status_code == 503
    server_factory.assert_not_called()
    assert "requires TLS for Gmail" in caplog.text


@pytest.mark.django_db
def test_designer_does_not_send_shared_gmail_credentials_to_another_smtp_host(
    client, django_user_model, gmail_smtp, settings
):
    _, server = gmail_smtp
    settings.EMAIL_HOST = "relay.example.com"
    settings.DEFAULT_FROM_EMAIL = "crosscut@example.com"
    server.sendmail.side_effect = None
    shared = django_user_model.objects.create_user(username="shared-mailbox")
    _save_designer_smtp_credential(shared, "shared@example.com", use_globally=True)

    response = _post_designer_submission(client, "save")

    assert response.status_code == 200
    server.login.assert_not_called()
    assert server.sendmail.call_args.args[0] == "crosscut@example.com"

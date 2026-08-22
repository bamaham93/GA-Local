from __future__ import annotations

from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.template.loader import render_to_string
from django.utils import timezone

from inventory.services.operational_email import send_operational_email

from .models import UserEmailCredential


def format_email_recipients(recipients: list[str] | str) -> str:
    if isinstance(recipients, str):
        return recipients
    return ", ".join(recipients)


def build_user_smtp_test_email(
    *, credential: UserEmailCredential, actor, recipients: list[str] | str
):
    sent_at = timezone.localtime()
    timestamp = sent_at.strftime("%Y-%m-%d %H:%M:%S %Z")
    recipient_label = format_email_recipients(recipients)
    subject = f"CrossCut user SMTP test - {credential.sender_email} - {timestamp}"
    body = "\n".join(
        [
            "CrossCut user SMTP delivery is working.",
            "",
            f"CrossCut user: {credential.user.get_username()}",
            f"Requested by: {actor.get_username()}",
            f"Server timestamp: {timestamp}",
            f"Sender: {credential.sender_email}",
            f"Recipients: {recipient_label}",
        ]
    )
    return subject, body


def _credential_app_password(credential: UserEmailCredential) -> tuple[bool, str, str]:
    try:
        app_password = credential.get_app_password()
    except (ImproperlyConfigured, ValidationError) as exc:
        if isinstance(exc, ValidationError):
            error_message = "; ".join(exc.messages)
        else:
            error_message = str(exc)
        credential.mark_test_failure(error_message)
        return False, "", error_message

    if not credential.is_enabled:
        error_message = "User SMTP credential is disabled."
        credential.mark_test_failure(error_message)
        return False, "", error_message
    if not app_password:
        error_message = "No Google App Password is stored for this user."
        credential.mark_test_failure(error_message)
        return False, "", error_message
    return True, app_password, ""


def _send_with_user_credential(
    *,
    credential: UserEmailCredential,
    recipients: list[str],
    subject: str,
    body: str,
    html_body: str,
    log_label: str,
) -> tuple[bool, int, str]:
    ok, app_password, error_message = _credential_app_password(credential)
    if not ok:
        return False, 0, error_message

    total_sent = 0
    failures = []
    for recipient in recipients:
        accepted, sent_count, error_message, _details = send_operational_email(
            subject=subject,
            body=body,
            html_body=html_body,
            from_email=credential.sender_email,
            recipient=recipient,
            log_label=log_label,
            smtp_username=credential.sender_email,
            smtp_password=app_password,
        )
        if accepted:
            total_sent += sent_count
        else:
            failures.append(f"{recipient}: {error_message}")

    if failures:
        error_message = "; ".join(failures)
        credential.mark_test_failure(error_message)
        return False, total_sent, error_message

    credential.mark_test_success()
    return True, total_sent, ""


def send_user_email_credential_test(
    *, credential: UserEmailCredential, actor, recipients: list[str], body: str
) -> tuple[bool, int, str]:
    subject, _ = build_user_smtp_test_email(
        credential=credential, actor=actor, recipients=recipients
    )
    recipient_label = format_email_recipients(recipients)
    html_body = render_to_string(
        "emails/smtp_test.html",
        {
            "preheader": "CrossCut user SMTP delivery is working.",
            "title": "User SMTP Credential Test",
            "eyebrow": "CrossCut Account Email",
            "lead": "CrossCut user SMTP delivery is working.",
            "body": body,
            "details": [
                ("CrossCut user", credential.user.get_username()),
                ("Requested by", actor.get_username()),
                ("Sender", credential.sender_email),
                ("Recipients", recipient_label),
            ],
            "footer_year": timezone.localtime().year,
        },
    )
    return _send_with_user_credential(
        credential=credential,
        recipients=recipients,
        subject=subject,
        body=body,
        html_body=html_body,
        log_label="CrossCut user SMTP test email",
    )

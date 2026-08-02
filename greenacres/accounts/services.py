from __future__ import annotations

from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.utils import timezone

from inventory.services.operational_email import send_operational_email

from .models import UserEmailCredential


def build_user_smtp_test_email(
    *, credential: UserEmailCredential, actor, recipient: str
):
    sent_at = timezone.localtime()
    timestamp = sent_at.strftime("%Y-%m-%d %H:%M:%S %Z")
    subject = f"CrossCut user SMTP test - {credential.sender_email} - {timestamp}"
    body = "\n".join(
        [
            "CrossCut user SMTP delivery is working.",
            "",
            f"CrossCut user: {credential.user.get_username()}",
            f"Requested by: {actor.get_username()}",
            f"Server timestamp: {timestamp}",
            f"Sender: {credential.sender_email}",
            f"Recipient: {recipient}",
        ]
    )
    return subject, body


def send_user_email_credential_test(
    *, credential: UserEmailCredential, actor, recipient: str, body: str
) -> tuple[bool, int, str]:
    try:
        app_password = credential.get_app_password()
    except (ImproperlyConfigured, ValidationError) as exc:
        if isinstance(exc, ValidationError):
            error_message = "; ".join(exc.messages)
        else:
            error_message = str(exc)
        credential.mark_test_failure(error_message)
        return False, 0, error_message

    if not credential.is_enabled:
        error_message = "User SMTP credential is disabled."
        credential.mark_test_failure(error_message)
        return False, 0, error_message
    if not app_password:
        error_message = "No Google App Password is stored for this user."
        credential.mark_test_failure(error_message)
        return False, 0, error_message

    subject, _ = build_user_smtp_test_email(
        credential=credential, actor=actor, recipient=recipient
    )
    accepted, sent_count, error_message, _details = send_operational_email(
        subject=subject,
        body=body,
        from_email=credential.sender_email,
        recipient=recipient,
        log_label="CrossCut user SMTP test email",
        smtp_username=credential.sender_email,
        smtp_password=app_password,
    )
    if accepted:
        credential.mark_test_success()
    else:
        credential.mark_test_failure(error_message)
    return accepted, sent_count, error_message

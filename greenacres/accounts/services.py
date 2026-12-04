from __future__ import annotations

from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.template.loader import render_to_string
from django.utils import timezone

from inventory.services.operational_email import (
    record_operational_email_attempt,
    send_operational_email,
)

from .models import UserEmailCredential, UserEmailCredentialSettings


def format_email_recipients(recipients: list[str] | str) -> str:
    if isinstance(recipients, str):
        return recipients
    return ", ".join(recipients)


def user_smtp_credential(user) -> UserEmailCredential | None:
    if not user or not getattr(user, "is_authenticated", False):
        return None
    return UserEmailCredential.objects.filter(user=user).select_related("user").first()


def global_smtp_credential() -> UserEmailCredential | None:
    settings_obj = (
        UserEmailCredentialSettings.objects.select_related("global_smtp_user")
        .filter(singleton_key="default")
        .first()
    )
    if not settings_obj or not settings_obj.global_smtp_user_id:
        return None
    return user_smtp_credential(settings_obj.global_smtp_user)


def credential_app_password(
    credential: UserEmailCredential, *, mark_failure: bool = False
) -> tuple[bool, str, str]:
    try:
        app_password = credential.get_app_password()
    except (ImproperlyConfigured, ValidationError) as exc:
        if isinstance(exc, ValidationError):
            error_message = "; ".join(exc.messages)
        else:
            error_message = str(exc)
        if mark_failure:
            credential.mark_test_failure(error_message)
        return False, "", error_message

    if not credential.is_enabled:
        error_message = "User SMTP credential is disabled."
        if mark_failure:
            credential.mark_test_failure(error_message)
        return False, "", error_message
    if not app_password:
        error_message = "No Google App Password is stored for this user."
        if mark_failure:
            credential.mark_test_failure(error_message)
        return False, "", error_message
    return True, app_password, ""


def _credential_sender(
    credential: UserEmailCredential | None, *, source: str, missing_message: str
) -> dict[str, object]:
    if not credential:
        return {
            "configured": False,
            "error": missing_message,
            "sender_source": source,
        }
    if not credential.is_enabled:
        return {
            "configured": False,
            "error": f"SMTP credential for {credential.user.get_username()} is disabled.",
            "sender_source": source,
        }
    if not credential.has_app_password:
        return {
            "configured": False,
            "error": (
                f"No Google App Password is stored for "
                f"{credential.user.get_username()}."
            ),
            "sender_source": source,
        }
    ok, password, error_message = credential_app_password(credential)
    if not ok:
        return {
            "configured": False,
            "error": error_message,
            "sender_source": source,
        }
    return {
        "configured": True,
        "from_email": credential.sender_email,
        "smtp_username": credential.sender_email,
        "smtp_password": password,
        "sender_source": source,
        "credential": credential,
        "credential_user": credential.user.get_username(),
    }


def resolve_user_smtp_sender(user) -> dict[str, object]:
    actor_sender = _credential_sender(
        user_smtp_credential(user),
        source="user",
        missing_message=(
            "No SMTP credential is saved for your account. Configure one on "
            "your account or ask an admin to set a global SMTP fallback user."
        ),
    )
    if actor_sender["configured"]:
        return actor_sender

    global_sender = _credential_sender(
        global_smtp_credential(),
        source="global",
        missing_message=(
            "No global SMTP fallback user is configured in Django Admin."
        ),
    )
    if global_sender["configured"]:
        return global_sender

    return {
        "configured": False,
        "error": f"{actor_sender['error']} {global_sender['error']}",
        "sender_source": "global",
    }


def resolve_operational_smtp_sender(user) -> dict[str, object]:
    global_credential = global_smtp_credential()
    actor_credential = user_smtp_credential(user)
    actor_is_global_fallback = (
        actor_credential is not None
        and global_credential is not None
        and actor_credential.user_id == global_credential.user_id
    )

    if not actor_is_global_fallback:
        actor_sender = _credential_sender(
            actor_credential,
            source="user",
            missing_message=(
                "No SMTP credential is saved for your account. Configure one on "
                "your account or ask an admin to set a global SMTP fallback user."
            ),
        )
        if actor_sender["configured"]:
            return actor_sender
    else:
        actor_sender = None

    global_sender = _credential_sender(
        global_credential,
        source="global",
        missing_message=(
            "No global SMTP fallback user is configured in Django Admin."
        ),
    )
    if global_sender["configured"]:
        return global_sender

    actor_error = (
        actor_sender["error"]
        if actor_sender is not None
        else "The acting user is the configured global SMTP fallback user."
    )
    return {
        "configured": False,
        "error": f"{actor_error} {global_sender['error']}",
        "sender_source": "global",
    }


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
    return credential_app_password(credential, mark_failure=True)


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
        for recipient in recipients:
            record_operational_email_attempt(
                log_label=log_label,
                status="failed",
                subject=subject,
                from_email=credential.sender_email,
                recipient=recipient,
                smtp_username=credential.sender_email,
                error_message=error_message,
                details={"error_type": "CredentialConfigurationError"},
            )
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

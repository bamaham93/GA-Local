"""Shared SMTP delivery helpers for operational email workflows."""
from __future__ import annotations

import logging
import smtplib

from django.conf import settings
from django.core.mail import get_connection, send_mail

logger = logging.getLogger(__name__)

_RUNTIME_SMTP_USERNAME = ""
_RUNTIME_SMTP_APP_PASSWORD = ""
DEV_ENVIRONMENT_NAMES = {"dev", "development", "local"}


def runtime_smtp_credentials_allowed() -> bool:
    environment = getattr(settings, "CROSSCUT_DISCOVERY_ENV", "production")
    return str(environment).strip().lower() in DEV_ENVIRONMENT_NAMES


def apply_environment_subject_suffix(subject: str) -> str:
    environment = getattr(settings, "CROSSCUT_DISCOVERY_ENV", "production")
    if str(environment).strip().lower() not in DEV_ENVIRONMENT_NAMES:
        return subject
    if subject.rstrip().endswith(" DEV"):
        return subject
    return f"{subject} DEV"


def set_runtime_smtp_username(username: str) -> None:
    """Set a dev-session SMTP username without persisting it."""
    global _RUNTIME_SMTP_USERNAME
    _RUNTIME_SMTP_USERNAME = username


def set_runtime_smtp_app_password(app_password: str) -> None:
    """Set a dev-session SMTP app password without persisting it."""
    global _RUNTIME_SMTP_APP_PASSWORD
    _RUNTIME_SMTP_APP_PASSWORD = app_password


def clear_runtime_smtp_credentials() -> None:
    global _RUNTIME_SMTP_USERNAME, _RUNTIME_SMTP_APP_PASSWORD
    _RUNTIME_SMTP_USERNAME = ""
    _RUNTIME_SMTP_APP_PASSWORD = ""


def smtp_backend_status() -> dict[str, object]:
    settings_username_configured = bool(getattr(settings, "EMAIL_HOST_USER", ""))
    runtime_username_configured = bool(_RUNTIME_SMTP_USERNAME)
    settings_password_configured = bool(getattr(settings, "EMAIL_HOST_PASSWORD", ""))
    runtime_password_configured = bool(_RUNTIME_SMTP_APP_PASSWORD)
    return {
        "backend": getattr(settings, "EMAIL_BACKEND", ""),
        "host": getattr(settings, "EMAIL_HOST", ""),
        "port": getattr(settings, "EMAIL_PORT", ""),
        "use_tls": getattr(settings, "EMAIL_USE_TLS", False),
        "sender": getattr(settings, "DEFAULT_FROM_EMAIL", ""),
        "username_configured": settings_username_configured
        or runtime_username_configured,
        "settings_username_configured": settings_username_configured,
        "runtime_username_configured": runtime_username_configured,
        "runtime_username_allowed": runtime_smtp_credentials_allowed()
        and not settings_username_configured,
        "password_configured": settings_password_configured
        or runtime_password_configured,
        "settings_password_configured": settings_password_configured,
        "runtime_password_configured": runtime_password_configured,
        "runtime_password_allowed": runtime_smtp_credentials_allowed()
        and not settings_password_configured,
        "app_password_url": "https://myaccount.google.com/apppasswords",
    }


def smtp_exception_details(exc: Exception) -> dict[str, object]:
    details: dict[str, object] = {
        "error_type": exc.__class__.__name__,
        "error": str(exc),
    }
    if isinstance(exc, smtplib.SMTPResponseException):
        details["smtp_code"] = exc.smtp_code
        smtp_error = exc.smtp_error
        if isinstance(smtp_error, bytes):
            smtp_error = smtp_error.decode("utf-8", errors="replace")
        details["smtp_error"] = smtp_error
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        details["recipients"] = {
            recipient: (code, error.decode("utf-8", errors="replace"))
            if isinstance(error, bytes)
            else (code, error)
            for recipient, (code, error) in exc.recipients.items()
        }
    return details


def smtp_user_error_message(exc: Exception) -> str:
    details = smtp_exception_details(exc)
    if "smtp_code" in details and details.get("smtp_error"):
        return (
            "SMTP email failed. "
            f"SMTP {details['smtp_code']}: {details['smtp_error']}"
        )
    return f"SMTP email failed: {details['error']}"


def send_operational_email(
    *,
    subject: str,
    body: str,
    html_body: str | None = None,
    from_email: str,
    recipient: str,
    log_label: str,
    smtp_username: str | None = None,
    smtp_password: str | None = None,
) -> tuple[bool, int, str, dict[str, object]]:
    """Send one operational email and return structured SMTP-attempt details."""
    subject = apply_environment_subject_suffix(subject)
    status = smtp_backend_status()
    connection = None
    effective_smtp_username = smtp_username or getattr(settings, "EMAIL_HOST_USER", "")
    if smtp_username and smtp_password:
        connection = get_connection(
            username=smtp_username,
            password=smtp_password,
            fail_silently=False,
        )
    elif (
        not status["settings_password_configured"]
        and _RUNTIME_SMTP_APP_PASSWORD
    ):
        connection = get_connection(
            username=getattr(settings, "EMAIL_HOST_USER", "")
            or _RUNTIME_SMTP_USERNAME
            or None,
            password=_RUNTIME_SMTP_APP_PASSWORD,
            fail_silently=False,
        )
        effective_smtp_username = (
            getattr(settings, "EMAIL_HOST_USER", "") or _RUNTIME_SMTP_USERNAME
        )

    context = {
        "from_email": from_email,
        "recipient": recipient,
        "host": status["host"],
        "port": status["port"],
        "use_tls": status["use_tls"],
        "username_configured": status["username_configured"] or bool(smtp_username),
        "password_configured": status["password_configured"] or bool(smtp_password),
        "smtp_username": effective_smtp_username,
    }
    try:
        sent_count = send_mail(
            subject,
            body,
            from_email,
            [recipient],
            fail_silently=False,
            connection=connection,
            html_message=html_body,
        )
    except Exception as exc:
        details = smtp_exception_details(exc)
        logger.exception(
            "%s failed",
            log_label,
            extra={"smtp_delivery": {**context, **details}},
        )
        return False, 0, smtp_user_error_message(exc), details

    logger.info(
        "%s accepted by SMTP server",
        log_label,
        extra={"smtp_delivery": {**context, "sent_count": sent_count}},
    )
    return True, sent_count, "", {}

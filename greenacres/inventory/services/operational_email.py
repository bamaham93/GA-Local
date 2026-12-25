"""Shared SMTP delivery helpers for operational email workflows."""
from __future__ import annotations

import logging
import smtplib
import socket
from email.message import MIMEPart

from django.conf import settings
from django.core.mail import EmailMultiAlternatives, get_connection, send_mail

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


def smtp_outcome_is_uncertain(exc: Exception) -> bool:
    """True when the connection died without the server giving an answer.

    A refused login, sender, recipient or message is a definite failure. A
    dropped connection or timeout may follow a message the server already took.
    """
    if isinstance(exc, (ConnectionRefusedError, socket.gaierror)):
        return False
    return isinstance(
        exc, (smtplib.SMTPServerDisconnected, TimeoutError, ConnectionError)
    )


def smtp_user_error_message(exc: Exception) -> str:
    details = smtp_exception_details(exc)
    if "smtp_code" in details and details.get("smtp_error"):
        return (
            "SMTP email failed. "
            f"SMTP {details['smtp_code']}: {details['smtp_error']}"
        )
    return f"SMTP email failed: {details['error']}"


def _short(value: object, max_length: int = 500) -> str:
    return str(value or "")[:max_length]


def _recipient_list(recipient: str | list[str] | tuple[str, ...]) -> list[str]:
    if isinstance(recipient, str):
        return [recipient]
    return list(recipient)


def record_operational_email_attempt(
    *,
    log_label: str,
    status: str,
    subject: str,
    from_email: str,
    recipient: str,
    smtp_username: str,
    sent_count: int = 0,
    error_message: str = "",
    details: dict[str, object] | None = None,
) -> None:
    """Persist an SMTP attempt audit row without interrupting email workflows."""
    try:
        from inventory.models import OperationalEmailAttempt

        details = details or {}
        OperationalEmailAttempt.objects.create(
            log_label=_short(log_label, 120),
            status=status,
            subject=_short(subject, 255),
            from_email=_short(from_email, 254),
            recipient=_short(recipient, 500),
            smtp_username=_short(smtp_username, 254),
            sent_count=sent_count,
            error=_short(error_message),
            error_type=_short(details.get("error_type"), 120),
            smtp_code=_short(details.get("smtp_code"), 20),
            smtp_error=_short(details.get("smtp_error")),
            details=details,
        )
    except Exception:
        logger.exception("Failed to record operational email attempt")


def _send_with_files(
    subject, body, from_email, recipients, connection, html_body, images, attachments
):
    connection = connection or get_connection(fail_silently=False)
    message = EmailMultiAlternatives(
        subject, body, from_email, recipients, connection=connection
    )
    if html_body:
        message.attach_alternative(html_body, "text/html")
    for image in images:
        inline = MIMEPart()
        inline.set_content(
            image.content,
            maintype="image",
            subtype=image.subtype,
            disposition="inline",
            cid=f"<{image.cid}>",
        )
        message.attach(inline)
        message.attach(image.filename, image.content, f"image/{image.subtype}")
    for file in attachments:
        message.attach(file.filename, file.content, file.mimetype)
    try:
        # Connect first: a failure here is certain, because nothing was sent yet.
        connection.open()
    except Exception as exc:
        exc.before_send = True
        raise
    try:
        return message.send(fail_silently=False)
    finally:
        try:
            connection.close()
        except Exception:  # the message was already answered; closing cannot undo it
            logger.warning("SMTP connection did not close cleanly", exc_info=True)


def send_operational_email(
    *,
    subject: str,
    body: str,
    html_body: str | None = None,
    from_email: str,
    recipient: str | list[str] | tuple[str, ...],
    log_label: str,
    smtp_username: str | None = None,
    smtp_password: str | None = None,
    attempt_details: dict[str, object] | None = None,
    images=(),
    attachments=(),
) -> tuple[bool, int, str, dict[str, object]]:
    """Send one operational email and return structured SMTP-attempt details.

    ``images`` are ``notifications.events.InlineImage`` values. Each one is embedded
    for the HTML body and attached as an ordinary file. ``attachments`` are
    ``notifications.events.Attachment`` values.
    """
    subject = apply_environment_subject_suffix(subject)
    recipients = _recipient_list(recipient)
    recipient_label = ", ".join(recipients)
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
        "recipient": recipient_label,
        "recipients": recipients,
        "host": status["host"],
        "port": status["port"],
        "use_tls": status["use_tls"],
        "username_configured": status["username_configured"] or bool(smtp_username),
        "password_configured": status["password_configured"] or bool(smtp_password),
        "smtp_username": effective_smtp_username,
    }
    try:
        if images or attachments:
            sent_count = _send_with_files(
                subject,
                body,
                from_email,
                recipients,
                connection,
                html_body,
                images,
                attachments,
            )
        else:
            sent_count = send_mail(
                subject,
                body,
                from_email,
                recipients,
                fail_silently=False,
                connection=connection,
                html_message=html_body,
            )
    except Exception as exc:
        details = {**(attempt_details or {}), **smtp_exception_details(exc)}
        if smtp_outcome_is_uncertain(exc) and not getattr(exc, "before_send", False):
            details["uncertain"] = True
        error_message = smtp_user_error_message(exc)
        record_operational_email_attempt(
            log_label=log_label,
            status="failed",
            subject=subject,
            from_email=from_email,
            recipient=recipient_label,
            smtp_username=effective_smtp_username,
            sent_count=0,
            error_message=error_message,
            details=details,
        )
        logger.exception(
            "%s failed",
            log_label,
            extra={"smtp_delivery": {**context, **details}},
        )
        return False, 0, error_message, details

    record_operational_email_attempt(
        log_label=log_label,
        status="sent",
        subject=subject,
        from_email=from_email,
        recipient=recipient_label,
        smtp_username=effective_smtp_username,
        sent_count=sent_count,
        details=attempt_details,
    )
    logger.info(
        "%s accepted by SMTP server",
        log_label,
        extra={"smtp_delivery": {**context, "sent_count": sent_count}},
    )
    return True, sent_count, "", {}

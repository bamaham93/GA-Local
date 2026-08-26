from __future__ import annotations

from pathlib import Path

from django.conf import settings
from django.core.mail import EmailMessage, get_connection
from django.utils import timezone

from accounts.services import resolve_user_smtp_sender
from inventory.services.operational_email import (
    apply_environment_subject_suffix,
    record_operational_email_attempt,
    smtp_exception_details,
    smtp_user_error_message,
)
from maintenance.tasks import create_sqlite_backup_artifact


LOG_LABEL = "SQLite database backup email"


def _settings_smtp_sender() -> dict[str, object]:
    smtp_username = getattr(settings, "EMAIL_HOST_USER", "")
    smtp_password = getattr(settings, "EMAIL_HOST_PASSWORD", "")
    if not smtp_username or not smtp_password:
        return {
            "configured": False,
            "error": "Server SMTP username/password are not configured.",
            "sender_source": "settings",
        }
    return {
        "configured": True,
        "from_email": getattr(settings, "DEFAULT_FROM_EMAIL", "") or smtp_username,
        "smtp_username": smtp_username,
        "smtp_password": smtp_password,
        "sender_source": "settings",
    }


def _backup_smtp_sender(actor) -> dict[str, object]:
    user_sender = resolve_user_smtp_sender(actor)
    if user_sender["configured"]:
        return user_sender

    settings_sender = _settings_smtp_sender()
    if settings_sender["configured"]:
        return settings_sender

    return {
        "configured": False,
        "error": f"{user_sender['error']} {settings_sender['error']}",
        "sender_source": user_sender["sender_source"],
    }


def _backup_subject(timestamp: str) -> str:
    return apply_environment_subject_suffix(f"CrossCut SQLite DB backup - {timestamp}")


def _backup_body(*, actor, artifact_path: Path, metadata: dict) -> str:
    sent_at = timezone.localtime().strftime("%Y-%m-%d %H:%M:%S %Z")
    return "\n".join(
        [
            "Attached is a compressed SQLite backup for CrossCut.",
            "",
            f"Requested by: {actor.get_username()}",
            f"Server timestamp: {sent_at}",
            f"Backup timestamp: {metadata['timestamp']}",
            f"Artifact: {artifact_path.name}",
            f"Size: {metadata['size_bytes']} bytes",
        ]
    )


def send_sqlite_backup_email(*, actor, recipient: str) -> tuple[bool, int, str, dict]:
    """Create a fresh SQLite backup artifact and email it as an attachment."""
    smtp_sender = _backup_smtp_sender(actor)
    if not smtp_sender["configured"]:
        subject = _backup_subject(timezone.localtime().strftime("%Y%m%d-%H%M%S"))
        error_message = str(smtp_sender["error"])
        record_operational_email_attempt(
            log_label=LOG_LABEL,
            status="failed",
            subject=subject,
            from_email="",
            recipient=recipient,
            smtp_username="",
            sent_count=0,
            error_message=error_message,
            details={
                "error_type": "CredentialConfigurationError",
                "sender_source": smtp_sender["sender_source"],
            },
        )
        return False, 0, error_message, {}

    metadata = create_sqlite_backup_artifact()
    artifact_path = Path(metadata["path"])
    subject = _backup_subject(metadata["timestamp"])
    body = _backup_body(actor=actor, artifact_path=artifact_path, metadata=metadata)
    connection = get_connection(
        username=smtp_sender["smtp_username"],
        password=smtp_sender["smtp_password"],
        fail_silently=False,
    )
    message = EmailMessage(
        subject=subject,
        body=body,
        from_email=smtp_sender["from_email"],
        to=[recipient],
        connection=connection,
    )
    message.attach_file(str(artifact_path), mimetype="application/gzip")

    try:
        sent_count = message.send(fail_silently=False)
    except Exception as exc:
        details = smtp_exception_details(exc)
        error_message = smtp_user_error_message(exc)
        record_operational_email_attempt(
            log_label=LOG_LABEL,
            status="failed",
            subject=subject,
            from_email=smtp_sender["from_email"],
            recipient=recipient,
            smtp_username=smtp_sender["smtp_username"],
            sent_count=0,
            error_message=error_message,
            details=details,
        )
        return False, 0, error_message, details

    record_operational_email_attempt(
        log_label=LOG_LABEL,
        status="sent",
        subject=subject,
        from_email=smtp_sender["from_email"],
        recipient=recipient,
        smtp_username=smtp_sender["smtp_username"],
        sent_count=sent_count,
        details={
            "artifact": artifact_path.name,
            "artifact_path": str(artifact_path),
            "size_bytes": metadata["size_bytes"],
            "backup_timestamp": metadata["timestamp"],
        },
    )
    return True, sent_count, "", metadata

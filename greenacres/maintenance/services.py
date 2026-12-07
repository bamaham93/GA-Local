from __future__ import annotations

import logging
from pathlib import Path

from django.conf import settings
from django.core.mail import EmailMessage, get_connection
from django.utils import timezone

from accounts.services import (
    format_email_recipients,
    resolve_operational_smtp_sender,
)
from inventory.services.operational_email import (
    apply_environment_subject_suffix,
    record_operational_email_attempt,
    smtp_exception_details,
    smtp_user_error_message,
)
from maintenance.ca_certificate import CaCertificateError, load_public_ca_certificate
from maintenance.tasks import create_sqlite_backup_artifact


logger = logging.getLogger(__name__)

LOG_LABEL = "SQLite database backup email"
CA_LOG_LABEL = "CA certificate email"
CA_ATTACHMENT_NAME = "rootCA.crt"
CA_MIMETYPE = "application/x-x509-ca-cert"


def _backup_smtp_sender(actor) -> dict[str, object]:
    return resolve_operational_smtp_sender(actor)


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


def _normalise_recipients(recipient: str | list[str]) -> list[str]:
    """Accept one address or several, dropping blanks and duplicates.

    The management card always sends to the configured backup address and may
    add one more, so the same address can arrive twice. Order is preserved so
    the configured recipient stays first in the audit row.
    """
    values = [recipient] if isinstance(recipient, str) else list(recipient)
    seen: dict[str, None] = {}
    for value in values:
        cleaned = (value or "").strip()
        if cleaned:
            seen.setdefault(cleaned, None)
    return list(seen)


def send_sqlite_backup_email(
    *, actor, recipient: str | list[str]
) -> tuple[bool, int, str, dict]:
    """Create a fresh SQLite backup artifact and email it as an attachment."""
    recipients = _normalise_recipients(recipient)
    if not recipients:
        return False, 0, "No backup recipient was provided.", {}
    recipient_label = format_email_recipients(recipients)

    smtp_sender = _backup_smtp_sender(actor)
    if not smtp_sender["configured"]:
        subject = _backup_subject(timezone.localtime().strftime("%Y%m%d-%H%M%S"))
        error_message = str(smtp_sender["error"])
        record_operational_email_attempt(
            log_label=LOG_LABEL,
            status="failed",
            subject=subject,
            from_email="",
            recipient=recipient_label,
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

    max_bytes = getattr(settings, "BACKUP_MAX_ATTACHMENT_BYTES", 0)
    if max_bytes and metadata["size_bytes"] > max_bytes:
        # Fail loudly rather than hand the provider an attachment it will
        # reject.  A backup that quietly stops arriving still looks healthy
        # from the outside, which is the worst failure mode available here.
        error_message = (
            f"Backup artifact is {metadata['size_bytes']} bytes, over the "
            f"{max_bytes} byte attachment limit. The database has outgrown "
            "email delivery -- move the backup to file storage."
        )
        record_operational_email_attempt(
            log_label=LOG_LABEL,
            status="failed",
            subject=subject,
            from_email=smtp_sender["from_email"],
            recipient=recipient_label,
            smtp_username=smtp_sender["smtp_username"],
            sent_count=0,
            error_message=error_message,
            details={
                "error_type": "AttachmentTooLarge",
                "artifact": artifact_path.name,
                "artifact_path": str(artifact_path),
                "size_bytes": metadata["size_bytes"],
                "max_bytes": max_bytes,
            },
        )
        logger.error(
            "%s: artifact too large to email: size_bytes=%s max_bytes=%s",
            LOG_LABEL,
            metadata["size_bytes"],
            max_bytes,
        )
        return False, 0, error_message, {}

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
        to=recipients,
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
            recipient=recipient_label,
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
        recipient=recipient_label,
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


def _ca_body(*, actor, fingerprint: str) -> str:
    sent_at = timezone.localtime().strftime("%Y-%m-%d %H:%M:%S %Z")
    return "\n".join(
        [
            "Attached is the CrossCut root certificate (rootCA.crt). Installing "
            "it once lets this phone trust https://gaga.local.",
            "",
            "iPhone (use Safari afterward):",
            "  1. Open the attachment. If it only previews, touch and hold it, "
            "choose Save to Files, then tap it in the Files app.",
            "  2. Settings > Profile Downloaded > Install.",
            "  3. Settings > General > About > Certificate Trust Settings, and "
            "turn on full trust for the CrossCut root. This is a separate step "
            "and is required.",
            "",
            "Android:",
            "  Settings > Security > Encryption & credentials > Install a "
            "certificate > CA certificate, then choose the file.",
            "",
            "Check it is genuine: the certificate's SHA-256 fingerprint should be",
            fingerprint,
            "",
            "This is the public certificate only. The private key never leaves "
            "the server and is never emailed.",
            "",
            f"Requested by: {actor.get_username()}",
            f"Server timestamp: {sent_at}",
        ]
    )


def send_ca_certificate_email(
    *, actor, recipient: str | list[str]
) -> tuple[bool, int, str, dict]:
    """Email the public CA root certificate as an attachment.

    Returns ``(accepted, sent_count, error_message, details)`` like the backup
    email.  The certificate is read through ``load_public_ca_certificate``,
    which refuses anything but a public certificate.
    """
    recipients = _normalise_recipients(recipient)
    subject = apply_environment_subject_suffix("CrossCut root certificate (rootCA.crt)")
    if not recipients:
        return False, 0, "No recipient was provided.", {}
    recipient_label = format_email_recipients(recipients)

    try:
        certificate = load_public_ca_certificate()
    except CaCertificateError as exc:
        error_message = str(exc)
        record_operational_email_attempt(
            log_label=CA_LOG_LABEL,
            status="failed",
            subject=subject,
            from_email="",
            recipient=recipient_label,
            smtp_username="",
            sent_count=0,
            error_message=error_message,
            details={"error_type": "CaCertificateError"},
        )
        return False, 0, error_message, {}

    smtp_sender = resolve_operational_smtp_sender(actor)
    if not smtp_sender["configured"]:
        error_message = str(smtp_sender["error"])
        record_operational_email_attempt(
            log_label=CA_LOG_LABEL,
            status="failed",
            subject=subject,
            from_email="",
            recipient=recipient_label,
            smtp_username="",
            sent_count=0,
            error_message=error_message,
            details={
                "error_type": "CredentialConfigurationError",
                "sender_source": smtp_sender["sender_source"],
            },
        )
        return False, 0, error_message, {}

    details = {
        "fingerprint_sha256": certificate.fingerprint_sha256,
        "path": str(certificate.path),
    }
    connection = get_connection(
        username=smtp_sender["smtp_username"],
        password=smtp_sender["smtp_password"],
        fail_silently=False,
    )
    message = EmailMessage(
        subject=subject,
        body=_ca_body(actor=actor, fingerprint=certificate.fingerprint_sha256),
        from_email=smtp_sender["from_email"],
        to=recipients,
        connection=connection,
    )
    message.attach(CA_ATTACHMENT_NAME, certificate.pem, CA_MIMETYPE)

    try:
        sent_count = message.send(fail_silently=False)
    except Exception as exc:
        failure = smtp_exception_details(exc)
        error_message = smtp_user_error_message(exc)
        record_operational_email_attempt(
            log_label=CA_LOG_LABEL,
            status="failed",
            subject=subject,
            from_email=smtp_sender["from_email"],
            recipient=recipient_label,
            smtp_username=smtp_sender["smtp_username"],
            sent_count=0,
            error_message=error_message,
            details={**failure, **details},
        )
        return False, 0, error_message, failure

    record_operational_email_attempt(
        log_label=CA_LOG_LABEL,
        status="sent",
        subject=subject,
        from_email=smtp_sender["from_email"],
        recipient=recipient_label,
        smtp_username=smtp_sender["smtp_username"],
        sent_count=sent_count,
        details=details,
    )
    return True, sent_count, "", details

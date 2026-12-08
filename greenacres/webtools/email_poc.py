"""Read-only Gmail subject lookup helpers for the staff email proof of concept."""

from __future__ import annotations

import imaplib
import logging
import re
import socket
import ssl
from email import message_from_bytes
from email.header import decode_header, make_header
from email.utils import parsedate_to_datetime
from html import unescape
from urllib.parse import quote

from django.conf import settings
from django.utils import timezone
from django.utils.html import strip_tags

logger = logging.getLogger(__name__)
GMAIL_BASE_URL = "https://mail.google.com/mail/u/0/"
MAX_SUBJECTS = 50


def _decode_header(value: str | None) -> str:
    if not value:
        return "(No subject)"
    try:
        return str(make_header(decode_header(value)))
    except (LookupError, UnicodeError, ValueError):
        return value


def _message_link(message_id: str | None) -> str:
    if not message_id:
        return GMAIL_BASE_URL
    query = quote(f"rfc822msgid:{str(message_id).strip()}", safe="")
    return f"{GMAIL_BASE_URL}#search/{query}"


def _message_date(value: str | None):
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return timezone.localtime(parsed)
    except (TypeError, ValueError, OverflowError):
        return None


def html_to_plain_text(safe_html: str) -> str:
    with_line_breaks = re.sub(
        r"<\s*(?:br\b|/\s*(?:p|div|li|h[1-6])\b)[^>]*>",
        "\n",
        safe_html,
        flags=re.IGNORECASE,
    )
    text = unescape(strip_tags(with_line_breaks)).replace("\xa0", " ")
    return "\n".join(line.strip() for line in text.splitlines() if line.strip())


def fetch_recent_subjects(limit: int = 30) -> tuple[list[dict], str]:
    """Fetch recent message headers in read-only mode; never request body data."""
    username = getattr(settings, "CROSSCUT_IMAP_USERNAME", "").strip()
    password = getattr(settings, "CROSSCUT_IMAP_APP_PASSWORD", "")
    if not username or not password:
        return [], "The received-mailbox connection is not configured yet."

    limit = max(1, min(int(limit), MAX_SUBJECTS))
    client = None
    try:
        client = imaplib.IMAP4_SSL(
            getattr(settings, "CROSSCUT_IMAP_HOST", "imap.gmail.com"),
            int(getattr(settings, "CROSSCUT_IMAP_PORT", 993)),
            timeout=float(getattr(settings, "CROSSCUT_IMAP_TIMEOUT_SECONDS", 10)),
        )
        client.login(username, password)
        status, _mailbox = client.select("INBOX", readonly=True)
        if status != "OK":
            return [], "Gmail did not allow the inbox to be opened read-only."

        status, data = client.uid("search", None, "ALL")
        if status != "OK":
            return [], "Gmail could not provide the current message list."
        uids = (data[0] or b"").split() if data else []
        recent_uids = sorted(uids, key=lambda uid: int(uid), reverse=True)[:limit]
        messages = []
        header_query = "(BODY.PEEK[HEADER.FIELDS (SUBJECT DATE MESSAGE-ID)])"
        for uid in recent_uids:
            status, fetched = client.uid("fetch", uid, header_query)
            if status != "OK" or not fetched:
                continue
            raw_header = next(
                (part[1] for part in fetched if isinstance(part, tuple) and part[1]),
                None,
            )
            if not raw_header:
                continue
            parsed = message_from_bytes(raw_header)
            message_id = parsed.get("Message-ID")
            messages.append(
                {
                    "subject": _decode_header(parsed.get("Subject")),
                    "date": _message_date(parsed.get("Date")),
                    "gmail_url": _message_link(message_id),
                }
            )
        return messages, ""
    except (
        imaplib.IMAP4.error,
        OSError,
        ssl.SSLError,
        socket.timeout,
        TimeoutError,
    ) as exc:
        # Keep provider details, mailbox addresses, and credentials out of logs and UI.
        logger.warning("Staff mailbox subject lookup failed (%s)", type(exc).__name__)
        return (
            [],
            "Gmail could not be reached. Check the mailbox settings and try again.",
        )
    finally:
        if client is not None:
            try:
                client.logout()
            except (imaplib.IMAP4.error, OSError, ssl.SSLError):
                logger.debug("IMAP logout did not complete cleanly")

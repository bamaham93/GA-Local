"""
Load the public root certificate that phones must trust for HTTPS.

CrossCut's HTTPS uses a private certificate authority (see docs/https.md).
Each phone has to install the CA's **public** certificate once.  This module
reads that file so it can be emailed from the admin or served by nginx.

The one rule: only ever the public certificate.  The CA's private key can mint
certificates that every phone trusts, so it must never leave the Pi.  The
loader therefore refuses to return anything unless the file is nothing but
CERTIFICATE blocks, and rejects any file that mentions a private key, whatever
it is named or wherever the setting points.  A misconfigured path fails loudly
instead of mailing a key.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from django.conf import settings

# A root certificate is about 1 KB.  Anything much larger is not what we think.
MAX_CERT_BYTES = 16 * 1024

_PEM_BLOCK = re.compile(r"-----BEGIN ([A-Z0-9 ]+)-----.*?-----END \1-----", re.DOTALL)


class CaCertificateError(Exception):
    """The configured CA certificate cannot be used.  Message is user-safe."""


@dataclass(frozen=True)
class CaCertificate:
    path: Path
    pem: bytes
    fingerprint_sha256: str


def _fingerprint(pem_block: str) -> str:
    lines = [
        line.strip()
        for line in pem_block.strip().splitlines()
        if line.strip() and not line.startswith("-----")
    ]
    # validate=True: the stdlib's lenient decoder silently drops junk, which
    # would let a block of garbage through with a meaningless fingerprint.
    try:
        der = base64.b64decode("".join(lines), validate=True)
    except binascii.Error as exc:
        raise ValueError("invalid base64") from exc
    # An X.509 certificate is a DER SEQUENCE (0x30) and is never tiny.
    if len(der) < 64 or der[0] != 0x30:
        raise ValueError("not a DER certificate")
    digest = hashlib.sha256(der).hexdigest().upper()
    return ":".join(digest[i : i + 2] for i in range(0, len(digest), 2))


def load_public_ca_certificate(path: str | Path | None = None) -> CaCertificate:
    """
    Return the public CA certificate, or raise :class:`CaCertificateError`.

    *path* defaults to ``settings.CROSSCUT_CA_CERT_PATH``.
    """
    raw = str(
        path if path is not None else getattr(settings, "CROSSCUT_CA_CERT_PATH", "")
    )
    raw = raw.strip()
    if not raw:
        raise CaCertificateError(
            "CROSSCUT_CA_CERT_PATH is not set. Copy the public root certificate "
            "to the server and point this setting at it (see docs/https.md)."
        )

    cert_path = Path(raw)
    if "key" in cert_path.name.lower():
        raise CaCertificateError(
            "CROSSCUT_CA_CERT_PATH points at a file whose name contains 'key'. "
            "Only the public certificate may be configured here, never the "
            "private key."
        )

    try:
        if not cert_path.is_file():
            raise CaCertificateError(f"CA certificate file not found: {cert_path}")
        size = cert_path.stat().st_size
        if size > MAX_CERT_BYTES:
            raise CaCertificateError(
                f"{cert_path} is {size} bytes, too large to be a root certificate."
            )
        data = cert_path.read_bytes()
    except OSError as exc:
        raise CaCertificateError(
            f"Cannot read CA certificate {cert_path}: {exc.strerror or exc}"
        ) from exc

    try:
        text = data.decode("ascii")
    except UnicodeDecodeError as exc:
        raise CaCertificateError(f"{cert_path} is not a PEM text certificate.") from exc

    if "PRIVATE KEY" in text:
        raise CaCertificateError(
            f"{cert_path} contains a private key. Refusing to use it. Point "
            "CROSSCUT_CA_CERT_PATH at the public rootCA.pem only."
        )

    blocks = [(m.group(1), m.group(0)) for m in _PEM_BLOCK.finditer(text)]
    if not blocks or any(label != "CERTIFICATE" for label, _ in blocks):
        raise CaCertificateError(
            f"{cert_path} must contain only PEM CERTIFICATE blocks."
        )
    leftover = _PEM_BLOCK.sub("", text).strip()
    if leftover:
        raise CaCertificateError(
            f"{cert_path} contains unexpected content besides the certificate."
        )

    try:
        fingerprint = _fingerprint(blocks[0][1])
    except ValueError as exc:
        raise CaCertificateError(f"{cert_path} is not a valid certificate.") from exc

    return CaCertificate(path=cert_path, pem=data, fingerprint_sha256=fingerprint)

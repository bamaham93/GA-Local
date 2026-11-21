"""Emailing and loading the PUBLIC CA root certificate (docs/https.md)."""

import tempfile
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.mail import get_connection as django_get_connection
from django.test import TestCase, override_settings
from django.urls import reverse
from inventory.models import OperationalEmailAttempt
from maintenance.ca_certificate import (
    MAX_CERT_BYTES,
    CaCertificateError,
    load_public_ca_certificate,
)
from maintenance.services import CA_LOG_LABEL, send_ca_certificate_email

User = get_user_model()

# Throwaway self-signed certificate generated for these tests only.
CERT_PEM = """-----BEGIN CERTIFICATE-----
MIIBsjCCAVmgAwIBAgIUYbDS94BgjKv2lKRnBKJsTb4Uq/QwCgYIKoZIzj0EAwIw
LzEZMBcGA1UECgwQQ3Jvc3NDdXQgVGVzdCBDQTESMBAGA1UEAwwJdGVzdCByb290
MB4XDTI2MTEyMTIyMzExOFoXDTM2MTExODIyMzExOFowLzEZMBcGA1UECgwQQ3Jv
c3NDdXQgVGVzdCBDQTESMBAGA1UEAwwJdGVzdCByb290MFkwEwYHKoZIzj0CAQYI
KoZIzj0DAQcDQgAE6acUZUBHavGf9Pz2/YsIfxyXE5cklwHSU81PyB1M5b/7nUDS
Ip93zkQQFPHxyCMq6IuzsauoV36AQyfwyR+4SKNTMFEwHQYDVR0OBBYEFCDiMjUt
1mvZhF1R/r+L3ZqC1NY1MB8GA1UdIwQYMBaAFCDiMjUt1mvZhF1R/r+L3ZqC1NY1
MA8GA1UdEwEB/wQFMAMBAf8wCgYIKoZIzj0EAwIDRwAwRAIgYLwLFo7x6In8nGy7
Hn9rOPu2J1TQB6qNN7FLdSIXLl4CIGSqjuapABhQVpGIB5OJ1MwO/iTBQXR7s5Nc
cJzXIU0B
-----END CERTIFICATE-----
"""
CERT_FINGERPRINT = (
    "EC:76:B5:9C:C9:DC:24:CD:A4:A5:29:33:D0:1F:3F:A5:"
    "CF:54:29:D6:44:27:56:AF:35:F9:0F:CD:C5:5D:9F:31"
)
KEY_PEM = (
    "-----BEGIN PRIVATE KEY-----\n"
    "MIGHAgEAMBMGByqGSM49AgEGCCqGSM49AwEHBG0wawIBAQQgFAKEFAKEFAKEFAKE\n"
    "-----END PRIVATE KEY-----\n"
)


class CertFileMixin:
    def make_file(self, content, name="rootCA.crt", binary=False):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / name
        if binary:
            path.write_bytes(content)
        else:
            path.write_text(content)
        return path


class LoaderTests(CertFileMixin, TestCase):
    def test_loads_a_public_certificate_and_fingerprints_it(self):
        path = self.make_file(CERT_PEM)
        cert = load_public_ca_certificate(path)
        self.assertEqual(cert.fingerprint_sha256, CERT_FINGERPRINT)
        self.assertEqual(cert.pem, CERT_PEM.encode())

    @override_settings(CROSSCUT_CA_CERT_PATH="")
    def test_unset_path_is_an_error(self):
        with self.assertRaisesMessage(CaCertificateError, "not set"):
            load_public_ca_certificate()

    def test_reads_the_setting_by_default(self):
        path = self.make_file(CERT_PEM)
        with override_settings(CROSSCUT_CA_CERT_PATH=str(path)):
            self.assertEqual(
                load_public_ca_certificate().fingerprint_sha256, CERT_FINGERPRINT
            )

    def test_missing_file_is_an_error(self):
        with self.assertRaisesMessage(CaCertificateError, "not found"):
            load_public_ca_certificate("/nonexistent/rootCA.crt")

    def test_refuses_a_file_containing_a_private_key(self):
        path = self.make_file(CERT_PEM + KEY_PEM)
        with self.assertRaisesMessage(CaCertificateError, "private key"):
            load_public_ca_certificate(path)

    def test_refuses_a_key_even_under_an_innocent_name(self):
        path = self.make_file(KEY_PEM, name="rootCA.pem")
        with self.assertRaisesMessage(CaCertificateError, "private key"):
            load_public_ca_certificate(path)

    def test_refuses_other_private_key_formats(self):
        for header in ("RSA PRIVATE KEY", "EC PRIVATE KEY", "ENCRYPTED PRIVATE KEY"):
            body = f"-----BEGIN {header}-----\nAAAA\n-----END {header}-----\n"
            path = self.make_file(body, name="x.pem")
            with self.assertRaisesMessage(CaCertificateError, "private key"):
                load_public_ca_certificate(path)

    def test_refuses_a_filename_that_looks_like_a_key(self):
        path = self.make_file(CERT_PEM, name="rootCA-key.pem")
        with self.assertRaisesMessage(CaCertificateError, "'key'"):
            load_public_ca_certificate(path)

    def test_refuses_non_certificate_pem_blocks(self):
        body = "-----BEGIN PUBLIC KEY-----\nAAAA\n-----END PUBLIC KEY-----\n"
        path = self.make_file(body)
        with self.assertRaisesMessage(CaCertificateError, "only PEM CERTIFICATE"):
            load_public_ca_certificate(path)

    def test_refuses_unexpected_content_around_the_certificate(self):
        path = self.make_file("hello\n" + CERT_PEM)
        with self.assertRaisesMessage(CaCertificateError, "unexpected content"):
            load_public_ca_certificate(path)

    def test_refuses_an_invalid_certificate_body(self):
        body = "-----BEGIN CERTIFICATE-----\n!!!!\n-----END CERTIFICATE-----\n"
        path = self.make_file(body)
        with self.assertRaises(CaCertificateError):
            load_public_ca_certificate(path)

    def test_refuses_oversized_and_binary_files(self):
        big = self.make_file("A" * (MAX_CERT_BYTES + 1))
        with self.assertRaisesMessage(CaCertificateError, "too large"):
            load_public_ca_certificate(big)
        binary = self.make_file(b"\xff\xfe\x00\x01", binary=True)
        with self.assertRaisesMessage(CaCertificateError, "not a PEM"):
            load_public_ca_certificate(binary)


SENDER = {
    "configured": True,
    "from_email": "admin@greenacres.info",
    "smtp_username": "admin@greenacres.info",
    "smtp_password": "app-password",
    "sender_source": "user",
}


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    CROSSCUT_DISCOVERY_ENV="test",
)
class SendCertificateTests(CertFileMixin, TestCase):
    def setUp(self):
        self.actor = User.objects.create_superuser(
            username="admin", email="admin@example.com", password="password"
        )

    @patch("maintenance.services.get_connection")
    @patch("maintenance.services.resolve_operational_smtp_sender")
    def test_sends_the_public_certificate_and_records_it(self, sender, conn):
        sender.return_value = SENDER
        conn.side_effect = django_get_connection
        path = self.make_file(CERT_PEM)

        with override_settings(CROSSCUT_CA_CERT_PATH=str(path)):
            accepted, sent, error, details = send_ca_certificate_email(
                actor=self.actor, recipient="me@example.com"
            )

        self.assertTrue(accepted, error)
        self.assertEqual(sent, 1)
        self.assertEqual(details["fingerprint_sha256"], CERT_FINGERPRINT)
        message = mail.outbox[0]
        self.assertEqual(message.to, ["me@example.com"])
        name, content, mimetype = message.attachments[0]
        self.assertEqual(name, "rootCA.crt")
        self.assertEqual(mimetype, "application/x-x509-ca-cert")
        self.assertEqual(content, CERT_PEM.encode())
        self.assertIn(CERT_FINGERPRINT, message.body)
        self.assertNotIn("PRIVATE", message.body)
        attempt = OperationalEmailAttempt.objects.get(log_label=CA_LOG_LABEL)
        self.assertEqual(attempt.status, OperationalEmailAttempt.Status.SENT)
        self.assertEqual(attempt.recipient, "me@example.com")

    @patch("maintenance.services.resolve_operational_smtp_sender")
    def test_a_key_file_is_never_emailed(self, sender):
        sender.return_value = SENDER
        path = self.make_file(CERT_PEM + KEY_PEM, name="rootCA.pem")

        with override_settings(CROSSCUT_CA_CERT_PATH=str(path)):
            accepted, sent, error, _ = send_ca_certificate_email(
                actor=self.actor, recipient="me@example.com"
            )

        self.assertFalse(accepted)
        self.assertEqual(sent, 0)
        self.assertIn("private key", error)
        self.assertEqual(mail.outbox, [])
        attempt = OperationalEmailAttempt.objects.get(log_label=CA_LOG_LABEL)
        self.assertEqual(attempt.status, OperationalEmailAttempt.Status.FAILED)

    @override_settings(CROSSCUT_CA_CERT_PATH="")
    @patch("maintenance.services.resolve_operational_smtp_sender")
    def test_unconfigured_path_fails_without_sending(self, sender):
        sender.return_value = SENDER
        accepted, _, error, _ = send_ca_certificate_email(
            actor=self.actor, recipient="me@example.com"
        )
        self.assertFalse(accepted)
        self.assertIn("CROSSCUT_CA_CERT_PATH", error)
        self.assertEqual(mail.outbox, [])

    @patch("maintenance.services.resolve_operational_smtp_sender")
    def test_missing_smtp_credential_fails_without_sending(self, sender):
        sender.return_value = {
            "configured": False,
            "error": "No global SMTP fallback user is configured in Django Admin.",
            "sender_source": "global",
        }
        path = self.make_file(CERT_PEM)
        with override_settings(CROSSCUT_CA_CERT_PATH=str(path)):
            accepted, _, error, _ = send_ca_certificate_email(
                actor=self.actor, recipient="me@example.com"
            )
        self.assertFalse(accepted)
        self.assertIn("No global SMTP fallback user", error)
        self.assertEqual(mail.outbox, [])

    def test_no_recipient_is_rejected(self):
        accepted, _, error, _ = send_ca_certificate_email(
            actor=self.actor, recipient="  "
        )
        self.assertFalse(accepted)
        self.assertIn("No recipient", error)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    CROSSCUT_DISCOVERY_ENV="test",
)
class AdminViewTests(CertFileMixin, TestCase):
    url_name = "admin:inventory_operationalemailattempt_email_ca_certificate"

    def setUp(self):
        self.superuser = User.objects.create_superuser(
            username="root", email="root@example.com", password="pw"
        )
        self.staff = User.objects.create_user(
            username="staff", password="pw", is_staff=True
        )

    def test_staff_who_are_not_superusers_are_refused(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse(self.url_name)).status_code, 403)

    def test_changelist_offers_the_button_to_superusers_only(self):
        changelist = reverse("admin:inventory_operationalemailattempt_changelist")
        self.client.force_login(self.superuser)
        self.assertContains(self.client.get(changelist), reverse(self.url_name))

    def test_form_shows_the_fingerprint(self):
        path = self.make_file(CERT_PEM)
        self.client.force_login(self.superuser)
        with override_settings(CROSSCUT_CA_CERT_PATH=str(path)):
            response = self.client.get(reverse(self.url_name))
        self.assertContains(response, CERT_FINGERPRINT)
        self.assertContains(response, "Email certificate")

    @override_settings(CROSSCUT_CA_CERT_PATH="")
    def test_unconfigured_shows_the_problem_and_no_form(self):
        self.client.force_login(self.superuser)
        response = self.client.get(reverse(self.url_name))
        self.assertContains(response, "CROSSCUT_CA_CERT_PATH")
        self.assertNotContains(response, "Email certificate")

    @patch("maintenance.services.get_connection")
    @patch("maintenance.services.resolve_operational_smtp_sender")
    def test_post_emails_the_certificate_to_the_chosen_address(self, sender, conn):
        sender.return_value = SENDER
        conn.side_effect = django_get_connection
        path = self.make_file(CERT_PEM)
        self.client.force_login(self.superuser)

        with override_settings(CROSSCUT_CA_CERT_PATH=str(path)):
            response = self.client.post(
                reverse(self.url_name), {"recipient": "phone@example.com"}
            )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(mail.outbox[0].to, ["phone@example.com"])
        self.assertEqual(mail.outbox[0].attachments[0][0], "rootCA.crt")

    def test_post_with_an_invalid_address_sends_nothing(self):
        path = self.make_file(CERT_PEM)
        self.client.force_login(self.superuser)
        with override_settings(CROSSCUT_CA_CERT_PATH=str(path)):
            response = self.client.post(reverse(self.url_name), {"recipient": "nope"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(mail.outbox, [])

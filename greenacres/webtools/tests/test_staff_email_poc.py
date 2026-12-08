import imaplib
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.template.loader import render_to_string
from django.test import TestCase, override_settings
from django.urls import reverse
from webtools.email_poc import fetch_recent_subjects

User = get_user_model()


class StaffEmailViewsTest(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user(
            username="mail-staff", password="pw", is_staff=True
        )
        self.operator = User.objects.create_user(
            username="mail-operator", password="pw", is_staff=False
        )
        self.subjects_url = reverse("webtools_staff_email_subjects")
        self.compose_url = reverse("webtools_staff_email_compose")

    def test_both_views_require_staff(self):
        self.client.force_login(self.operator)
        self.assertEqual(self.client.get(self.subjects_url).status_code, 403)
        self.assertEqual(self.client.get(self.compose_url).status_code, 403)

    @patch("webtools.views.send_operational_email")
    def test_compose_post_requires_csrf_token(self, send_email):
        client = self.client_class(enforce_csrf_checks=True)
        client.force_login(self.staff)

        response = client.post(
            self.compose_url,
            {
                "recipients": "one@example.com",
                "subject": "Hello",
                "body_html": "<p>Message</p>",
            },
        )

        self.assertEqual(response.status_code, 403)
        send_email.assert_not_called()

    def test_navigation_is_only_shown_to_staff(self):
        operator_nav = render_to_string("navbar.html", {"user": self.operator})
        staff_nav = render_to_string("navbar.html", {"user": self.staff})
        self.assertNotIn(self.subjects_url, operator_nav)
        self.assertNotIn(self.compose_url, operator_nav)
        self.assertIn(self.subjects_url, staff_nav)
        self.assertIn(self.compose_url, staff_nav)

    @patch("webtools.views.fetch_recent_subjects")
    def test_subject_page_shows_only_subject_and_date_link(self, fetch_subjects):
        fetch_subjects.return_value = (
            [
                {
                    "subject": "Encoded subject",
                    "date": None,
                    "gmail_url": "https://mail.google.com/mail/u/0/#search/id",
                }
            ],
            "",
        )
        self.client.force_login(self.staff)
        response = self.client.get(self.subjects_url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Encoded subject")
        self.assertContains(response, "Date unavailable")
        self.assertNotContains(response, "message body")
        fetch_subjects.assert_called_once_with()

    @patch("webtools.views.send_operational_email")
    @patch("webtools.views.resolve_operational_smtp_sender")
    def test_compose_sanitizes_html_and_sends_to_all_validated_recipients(
        self, resolve_sender, send_email
    ):
        resolve_sender.return_value = {
            "configured": True,
            "from_email": "staff@greenacres.info",
            "smtp_username": "staff@greenacres.info",
            "smtp_password": "test-only-password",
        }
        send_email.return_value = (True, 1, "", {})
        self.client.force_login(self.staff)

        response = self.client.post(
            self.compose_url,
            {
                "recipients": "one@example.com; two@example.com",
                "subject": "A non-ASCII subject - hello",
                "body_html": (
                    "<p>Hello <strong>there</strong>.</p>"
                    '<script>alert("bad")</script>'
                    '<a href="javascript:alert(1)">unsafe link</a>'
                ),
            },
        )

        self.assertRedirects(response, self.compose_url)
        send_email.assert_called_once()
        kwargs = send_email.call_args.kwargs
        self.assertEqual(kwargs["recipient"], ["one@example.com", "two@example.com"])
        self.assertEqual(kwargs["subject"], "A non-ASCII subject - hello")
        self.assertIn("<strong>there</strong>", kwargs["html_body"])
        self.assertNotIn("<script", kwargs["html_body"])
        self.assertNotIn("javascript:", kwargs["html_body"])
        self.assertIn("Hello there.", kwargs["body"])
        self.assertEqual(kwargs["smtp_password"], "test-only-password")

    @patch("webtools.views.send_operational_email")
    @patch("webtools.views.resolve_operational_smtp_sender")
    def test_invalid_recipient_prevents_any_send(self, resolve_sender, send_email):
        resolve_sender.return_value = {"configured": True}
        self.client.force_login(self.staff)

        response = self.client.post(
            self.compose_url,
            {
                "recipients": "one@example.com, not-an-address",
                "subject": "Hello",
                "body_html": "<p>Text</p>",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "no message was sent")
        send_email.assert_not_called()

    @patch("webtools.views.send_operational_email", return_value=(False, 0, "x", {}))
    @patch("webtools.views.resolve_operational_smtp_sender")
    def test_failed_send_preserves_content_and_shows_safe_error(
        self, resolve_sender, send_email
    ):
        resolve_sender.return_value = {
            "configured": True,
            "from_email": "staff@greenacres.info",
            "smtp_username": "staff@greenacres.info",
            "smtp_password": "test-only-password",
        }
        self.client.force_login(self.staff)

        response = self.client.post(
            self.compose_url,
            {
                "recipients": "one@example.com",
                "subject": "Hello",
                "body_html": "<p>Keep this content</p>",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Email could not be sent")
        self.assertContains(response, "Keep this content")
        self.assertNotContains(response, "test-only-password")
        send_email.assert_called_once()


@override_settings(
    CROSSCUT_IMAP_USERNAME="mailbox@example.com",
    CROSSCUT_IMAP_APP_PASSWORD="not-a-real-secret",
    CROSSCUT_IMAP_HOST="imap.example.com",
    CROSSCUT_IMAP_PORT=993,
    CROSSCUT_IMAP_TIMEOUT_SECONDS=4,
)
class ReadOnlyMailboxTest(TestCase):
    def test_fetches_only_headers_in_read_only_mode_and_decodes_subject(self):
        header = (
            b"Subject: =?utf-8?b?VXBkYXRlZCDigJMgTm93?=\r\n"
            b"Date: Tue, 08 Dec 2026 10:15:00 -0500\r\n"
            b"Message-ID: <unique-id@example.com>\r\n\r\n"
        )

        class FakeIMAP:
            def __init__(self):
                self.select_args = None
                self.fetch_calls = []

            def login(self, username, password):
                assert username == "mailbox@example.com"
                assert password == "not-a-real-secret"
                return "OK", []

            def select(self, mailbox, readonly=False):
                self.select_args = (mailbox, readonly)
                return "OK", [b"2"]

            def uid(self, command, *args):
                if command == "search":
                    return "OK", [b"12 11"]
                self.fetch_calls.append((command, args))
                return "OK", [(b"header metadata", header), b")"]

            def logout(self):
                return "BYE", []

        fake = FakeIMAP()
        with patch(
            "webtools.email_poc.imaplib.IMAP4_SSL", return_value=fake
        ) as connect:
            subjects, error = fetch_recent_subjects()

        self.assertEqual(error, "")
        self.assertEqual(len(subjects), 2)
        self.assertEqual(subjects[0]["subject"], "Updated – Now")
        self.assertIn(
            "rfc822msgid%3A%3Cunique-id%40example.com%3E", subjects[0]["gmail_url"]
        )
        self.assertEqual(fake.select_args, ("INBOX", True))
        self.assertTrue(
            all(
                "BODY.PEEK[HEADER.FIELDS" in args[1]
                for _command, args in fake.fetch_calls
            )
        )
        self.assertFalse(
            any("RFC822" == args[1] for _command, args in fake.fetch_calls)
        )
        connect.assert_called_once_with("imap.example.com", 993, timeout=4.0)

    @override_settings(CROSSCUT_IMAP_USERNAME="", CROSSCUT_IMAP_APP_PASSWORD="")
    @patch("webtools.email_poc.imaplib.IMAP4_SSL")
    def test_missing_credentials_return_safe_message_without_connecting(self, connect):
        subjects, error = fetch_recent_subjects()

        self.assertEqual(subjects, [])
        self.assertIn("not configured", error)
        connect.assert_not_called()

    @patch(
        "webtools.email_poc.imaplib.IMAP4_SSL",
        side_effect=imaplib.IMAP4.error("private provider diagnostic"),
    )
    def test_connection_failure_does_not_disclose_provider_details(self, _connect):
        subjects, error = fetch_recent_subjects()

        self.assertEqual(subjects, [])
        self.assertNotIn("private provider diagnostic", error)

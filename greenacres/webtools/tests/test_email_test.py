from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

User = get_user_model()


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    EMAIL_HOST="smtp.gmail.com",
    EMAIL_PORT=587,
    EMAIL_USE_TLS=True,
    EMAIL_HOST_USER="sender@greenacres.info",
    EMAIL_HOST_PASSWORD="app-password",
    DEFAULT_FROM_EMAIL="sender@greenacres.info",
    CROSSCUT_DISCOVERY_ENV="test",
    CROSSCUT_SMTP_TEST_RECIPIENT="monitor@greenacres.info",
)
class EmailTestViewTest(TestCase):
    def setUp(self):
        self.url = reverse("webtools_email_test")
        self.staff = User.objects.create_user(
            username="staff", password="pw", is_staff=True
        )
        self.non_staff = User.objects.create_user(
            username="operator", password="pw", is_staff=False
        )

    def test_requires_login(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response["Location"])

    def test_requires_staff(self):
        self.client.force_login(self.non_staff)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)

    def test_get_renders_preview_and_backend_status(self):
        self.client.force_login(self.staff)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "SMTP Email Test")
        self.assertContains(response, "monitor@greenacres.info")
        self.assertContains(response, "sender@greenacres.info")
        self.assertContains(response, "CrossCut SMTP test - test -")
        self.assertContains(response, "CrossCut SMTP delivery is working.")
        self.assertContains(response, "smtp.gmail.com")
        self.assertContains(response, "Configured")
        self.assertContains(response, 'name="recipient"')

    def test_post_sends_preview_email(self):
        self.client.force_login(self.staff)

        response = self.client.post(
            self.url, {"recipient": "custom-recipient@greenacres.info"}
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        sent = mail.outbox[0]
        self.assertIn("CrossCut SMTP test - test -", sent.subject)
        self.assertEqual(sent.from_email, "sender@greenacres.info")
        self.assertEqual(sent.to, ["custom-recipient@greenacres.info"])
        self.assertIn("Environment: test", sent.body)
        self.assertIn("User: staff", sent.body)
        self.assertIn("Sender: sender@greenacres.info", sent.body)
        self.assertIn("Recipient: custom-recipient@greenacres.info", sent.body)
        self.assertContains(response, "SMTP test email sent")
        self.assertContains(response, "custom-recipient@greenacres.info")

    def test_post_requires_valid_recipient_email(self):
        self.client.force_login(self.staff)

        response = self.client.post(self.url, {"recipient": "not-an-email"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 0)
        self.assertContains(response, "Enter a valid To email address.")
        self.assertContains(response, "not-an-email")

    @patch("webtools.views.send_mail", side_effect=RuntimeError("SMTP unavailable"))
    def test_post_shows_send_failure(self, mock_send_mail):
        self.client.force_login(self.staff)

        response = self.client.post(self.url, {"recipient": "monitor@greenacres.info"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "SMTP test email failed")
        self.assertContains(response, "SMTP unavailable")
        mock_send_mail.assert_called_once()

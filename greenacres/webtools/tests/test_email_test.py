import smtplib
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
    CROSSCUT_SMTP_TEST_FROM_EMAIL="jacob@greenacresoutdoor.com",
    CROSSCUT_DISCOVERY_ENV="test",
    CROSSCUT_SMTP_TEST_RECIPIENT="monitor@greenacres.info",
)
class EmailTestViewTest(TestCase):
    def setUp(self):
        from inventory.services import operational_email

        operational_email.clear_runtime_smtp_credentials()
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
        self.assertContains(response, "jacob@greenacresoutdoor.com")
        self.assertContains(response, "CrossCut SMTP test - test -")
        self.assertContains(response, "CrossCut SMTP delivery is working.")
        self.assertContains(response, "smtp.gmail.com")
        self.assertContains(response, "Configured")
        self.assertContains(response, 'name="recipient"')
        self.assertContains(response, 'name="from_email"')

    @override_settings(DEBUG=True, EMAIL_HOST_PASSWORD="")
    def test_get_shows_app_password_link_when_missing(self):
        self.client.force_login(self.staff)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Google App Password missing")
        self.assertContains(response, "EMAIL_HOST_PASSWORD")
        self.assertContains(response, "Open Google App Passwords")
        self.assertContains(response, "https://myaccount.google.com/apppasswords")
        self.assertContains(response, 'name="app_password"')
        self.assertContains(response, "Set for Test Session")

    @override_settings(DEBUG=True, EMAIL_HOST_USER="")
    def test_get_shows_username_form_when_missing(self):
        self.client.force_login(self.staff)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "SMTP Username missing")
        self.assertContains(response, "full email address")
        self.assertContains(response, 'name="username"')
        self.assertContains(response, "Set Username for Test Session")

    @override_settings(DEBUG=False, EMAIL_HOST_USER="")
    def test_get_hides_runtime_username_form_outside_debug(self):
        self.client.force_login(self.staff)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "EMAIL_HOST_USER")
        self.assertNotContains(response, 'name="username"')

    @override_settings(DEBUG=True, EMAIL_HOST_USER="")
    def test_post_sets_runtime_username_for_dev_session(self):
        self.client.force_login(self.staff)

        response = self.client.post(
            self.url,
            {
                "action": "set_username",
                "username": "jacob@greenacresoutdoor.com",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "SMTP username set for this dev server session.")
        self.assertContains(response, "SMTP username is set")

    @override_settings(DEBUG=True, EMAIL_HOST_USER="")
    def test_post_requires_valid_runtime_username(self):
        self.client.force_login(self.staff)

        response = self.client.post(
            self.url,
            {"action": "set_username", "username": "not-an-email"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Enter a valid SMTP username email address.")

    @override_settings(DEBUG=False, EMAIL_HOST_PASSWORD="")
    def test_get_hides_runtime_app_password_form_outside_debug(self):
        self.client.force_login(self.staff)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'name="app_password"')
        self.assertContains(response, "EMAIL_HOST_PASSWORD")

    @override_settings(DEBUG=True, EMAIL_HOST_PASSWORD="")
    def test_post_sets_runtime_app_password_for_dev_session(self):
        self.client.force_login(self.staff)

        response = self.client.post(
            self.url,
            {
                "action": "set_app_password",
                "app_password": "temporary-app-password",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response, "Google App Password set for this dev server session."
        )
        self.assertContains(response, "Google App Password is set")
        self.assertNotContains(response, "temporary-app-password")

    def test_post_sends_preview_email(self):
        self.client.force_login(self.staff)

        response = self.client.post(
            self.url,
            {
                "recipient": "custom-recipient@greenacres.info",
                "from_email": "jacob@greenacresoutdoor.com",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        sent = mail.outbox[0]
        self.assertIn("CrossCut SMTP test - test -", sent.subject)
        self.assertEqual(sent.from_email, "jacob@greenacresoutdoor.com")
        self.assertEqual(sent.to, ["custom-recipient@greenacres.info"])
        self.assertIn("Environment: test", sent.body)
        self.assertIn("User: staff", sent.body)
        self.assertIn("Sender: jacob@greenacresoutdoor.com", sent.body)
        self.assertIn("Recipient: custom-recipient@greenacres.info", sent.body)
        self.assertContains(response, "SMTP server accepted 1 message(s)")
        self.assertContains(response, "custom-recipient@greenacres.info")

    def test_post_requires_valid_recipient_email(self):
        self.client.force_login(self.staff)

        response = self.client.post(self.url, {"recipient": "not-an-email"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 0)
        self.assertContains(response, "Enter a valid To email address.")
        self.assertContains(response, "not-an-email")

    def test_post_requires_valid_from_email(self):
        self.client.force_login(self.staff)

        response = self.client.post(
            self.url,
            {
                "recipient": "monitor@greenacres.info",
                "from_email": "not-an-email",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 0)
        self.assertContains(response, "Enter a valid From email address.")
        self.assertContains(response, "not-an-email")

    @patch(
        "inventory.services.operational_email.send_mail",
        side_effect=RuntimeError("SMTP unavailable"),
    )
    def test_post_shows_send_failure(self, mock_send_mail):
        self.client.force_login(self.staff)

        response = self.client.post(
            self.url,
            {
                "recipient": "monitor@greenacres.info",
                "from_email": "jacob@greenacresoutdoor.com",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "SMTP test email failed: SMTP unavailable")
        self.assertContains(response, "SMTP unavailable")
        mock_send_mail.assert_called_once()

    @patch(
        "inventory.services.operational_email.send_mail",
        side_effect=smtplib.SMTPAuthenticationError(535, b"5.7.8 Bad credentials"),
    )
    def test_post_shows_smtp_error_code(self, mock_send_mail):
        self.client.force_login(self.staff)

        response = self.client.post(
            self.url,
            {
                "recipient": "monitor@greenacres.info",
                "from_email": "jacob@greenacresoutdoor.com",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "SMTP 535")
        self.assertContains(response, "5.7.8 Bad credentials")
        mock_send_mail.assert_called_once()

    @override_settings(DEBUG=True, EMAIL_HOST_USER="", EMAIL_HOST_PASSWORD="")
    @patch("inventory.services.operational_email.get_connection")
    @patch("inventory.services.operational_email.send_mail")
    def test_post_uses_runtime_app_password_when_settings_password_missing(
        self, mock_send_mail, mock_get_connection
    ):
        from inventory.services import operational_email

        operational_email.set_runtime_smtp_username("jacob@greenacresoutdoor.com")
        operational_email.set_runtime_smtp_app_password("temporary-app-password")
        connection = mock_get_connection.return_value
        self.client.force_login(self.staff)

        response = self.client.post(
            self.url,
            {
                "recipient": "monitor@greenacres.info",
                "from_email": "jacob@greenacresoutdoor.com",
            },
        )

        self.assertEqual(response.status_code, 200)
        mock_get_connection.assert_called_once_with(
            username="jacob@greenacresoutdoor.com",
            password="temporary-app-password",
            fail_silently=False,
        )
        self.assertEqual(mock_send_mail.call_args.kwargs["connection"], connection)

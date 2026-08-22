import smtplib
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import UserEmailCredential

User = get_user_model()
CREDENTIAL_TEST_KEY = "_V-oWUaqFi7Mhm2vNA5fWTyEI21Ni9FlMx7YKvz1R-0="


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
    CROSSCUT_SMTP_TEST_RECIPIENT="Jacob@greenacres.info",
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
        self.assertContains(response, "Jacob@greenacres.info")
        self.assertContains(response, "jacob@greenacresoutdoor.com")
        self.assertContains(response, "CrossCut SMTP test - test -")
        self.assertContains(response, "CrossCut SMTP delivery is working.")
        self.assertContains(response, "smtp.gmail.com")
        self.assertContains(response, "Configured")
        self.assertContains(response, 'name="recipient"')
        self.assertContains(response, 'name="from_email"')
        self.assertContains(response, 'name="body"')
        self.assertContains(response, "SMTP email HTML preview")
        self.assertContains(response, "SMTP Delivery Test")
        self.assertContains(response, "HTML Source")
        self.assertContains(response, 'id="smtp-test-html-preview"')
        self.assertContains(response, 'id="smtp-test-html-source"')
        self.assertContains(response, "renderHtmlWithMessage")
        self.assertContains(response, "attachShadow")
        self.assertContains(response, "messageInput.addEventListener")

    @override_settings(
        CROSSCUT_DISCOVERY_ENV="development",
        DEBUG=True,
        EMAIL_HOST_PASSWORD="",
    )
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

    @override_settings(
        CROSSCUT_DISCOVERY_ENV="development",
        DEBUG=True,
        EMAIL_HOST_USER="",
    )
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

    @override_settings(
        CROSSCUT_DISCOVERY_ENV="development",
        DEBUG=True,
        EMAIL_HOST_USER="",
    )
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
        self.assertContains(response, "Jacob@greenacres.info")

    @override_settings(
        CROSSCUT_DISCOVERY_ENV="development",
        DEBUG=True,
        EMAIL_HOST_USER="",
    )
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

    @override_settings(
        CROSSCUT_DISCOVERY_ENV="development",
        DEBUG=True,
        EMAIL_HOST_PASSWORD="",
    )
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
        self.assertContains(response, "Jacob@greenacres.info")

    @override_settings(
        CROSSCUT_DISCOVERY_ENV="production",
        DEBUG=True,
        EMAIL_HOST_PASSWORD="",
    )
    def test_get_hides_runtime_app_password_form_outside_development(self):
        self.client.force_login(self.staff)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'name="app_password"')
        self.assertContains(response, "EMAIL_HOST_PASSWORD")

    def test_post_sends_preview_email(self):
        self.client.force_login(self.staff)

        response = self.client.post(
            self.url,
            {
                "recipient": "custom-recipient@greenacres.info",
                "from_email": "jacob@greenacresoutdoor.com",
                "body": "Edited CrossCut SMTP test body.",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        sent = mail.outbox[0]
        self.assertIn("CrossCut SMTP test - test -", sent.subject)
        self.assertEqual(sent.from_email, "jacob@greenacresoutdoor.com")
        self.assertEqual(sent.to, ["custom-recipient@greenacres.info"])
        self.assertEqual(sent.body, "Edited CrossCut SMTP test body.")
        self.assertEqual(len(sent.alternatives), 1)
        html_body, mimetype = sent.alternatives[0]
        self.assertEqual(mimetype, "text/html")
        self.assertIn("CrossCut", html_body)
        self.assertIn("Edited CrossCut SMTP test body.", html_body)
        self.assertContains(response, "SMTP server accepted 1 message(s)")
        self.assertContains(response, "custom-recipient@greenacres.info")

    @override_settings(CROSSCUT_DISCOVERY_ENV="development")
    def test_post_appends_dev_to_subject_in_development(self):
        self.client.force_login(self.staff)

        response = self.client.post(
            self.url,
            {
                "recipient": "custom-recipient@greenacres.info",
                "from_email": "jacob@greenacresoutdoor.com",
                "body": "Edited CrossCut SMTP test body.",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        self.assertTrue(mail.outbox[0].subject.endswith(" DEV"))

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

    @override_settings(
        CROSSCUT_DISCOVERY_ENV="development",
        DEBUG=True,
        EMAIL_HOST_USER="",
        EMAIL_HOST_PASSWORD="",
    )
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

    @override_settings(
        CROSSCUT_DISCOVERY_ENV="development",
        DEBUG=True,
        EMAIL_HOST_USER="",
        EMAIL_HOST_PASSWORD="",
    )
    @patch("inventory.services.operational_email.logger.exception")
    @patch("inventory.services.operational_email.send_mail")
    def test_runtime_username_is_recorded_in_failure_logs(
        self, mock_send_mail, mock_logger_exception
    ):
        from inventory.services import operational_email

        operational_email.set_runtime_smtp_username("runtime@greenacres.info")
        operational_email.set_runtime_smtp_app_password("temporary-app-password")
        mock_send_mail.side_effect = RuntimeError("SMTP unavailable")

        accepted, _sent_count, _error_message, _details = (
            operational_email.send_operational_email(
                subject="Subject",
                body="Body",
                from_email="runtime@greenacres.info",
                recipient="monitor@greenacres.info",
                log_label="Runtime test",
            )
        )

        self.assertFalse(accepted)
        self.assertEqual(
            mock_logger_exception.call_args.kwargs["extra"]["smtp_delivery"][
                "smtp_username"
            ],
            "runtime@greenacres.info",
        )


@override_settings(
    CROSSCUT_CREDENTIAL_ENCRYPTION_KEY=CREDENTIAL_TEST_KEY,
    EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend",
    EMAIL_HOST="smtp.gmail.com",
    EMAIL_PORT=587,
    EMAIL_USE_TLS=True,
)
class EmailCredentialManagementViewTest(TestCase):
    def setUp(self):
        self.url = reverse("webtools_email_credentials")
        self.staff = User.objects.create_user(
            username="staff", password="pw", is_staff=True
        )
        self.user = User.objects.create_user(
            username="operator",
            password="pw",
            email="operator@greenacres.info",
            is_staff=False,
        )

    def test_requires_login(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response["Location"])

    def test_requires_staff(self):
        self.client.force_login(self.user)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)

    @override_settings(CROSSCUT_CREDENTIAL_ENCRYPTION_KEY="")
    def test_staff_get_warns_when_credential_encryption_key_missing(self):
        self.client.force_login(self.staff)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Credential encryption key missing")
        self.assertContains(response, "CROSSCUT_CREDENTIAL_ENCRYPTION_KEY")

    def test_staff_can_save_credential_for_another_user(self):
        self.client.force_login(self.staff)

        response = self.client.post(
            self.url,
            {
                "action": "save_email_credential",
                "user": self.user.pk,
                "sender_email": "operator@greenacres.info",
                "app_password": "operator-app-password",
                "is_enabled": "on",
            },
        )

        self.assertEqual(response.status_code, 200)
        credential = UserEmailCredential.objects.get(user=self.user)
        self.assertEqual(credential.sender_email, "operator@greenacres.info")
        self.assertTrue(credential.is_enabled)
        self.assertNotIn("operator-app-password", credential.encrypted_app_password)
        self.assertEqual(credential.get_app_password(), "operator-app-password")
        self.assertNotContains(response, "operator-app-password")

    def test_staff_save_credential_shows_validation_failure_message(self):
        self.client.force_login(self.staff)

        response = self.client.post(
            self.url,
            {
                "action": "save_email_credential",
                "user": self.user.pk,
                "sender_email": "",
                "app_password": "",
                "is_enabled": "on",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "SMTP credential was not saved. Check the highlighted fields.",
        )
        self.assertFalse(UserEmailCredential.objects.filter(user=self.user).exists())

    @patch("inventory.services.operational_email.get_connection")
    @patch("inventory.services.operational_email.send_mail")
    def test_staff_can_send_test_with_selected_user_credential(
        self, mock_send_mail, mock_get_connection
    ):
        mock_send_mail.return_value = 1
        credential = UserEmailCredential.objects.create(
            user=self.user,
            sender_email="operator@greenacres.info",
            is_enabled=True,
        )
        credential.set_app_password("operator-app-password")
        credential.save()
        connection = mock_get_connection.return_value
        self.client.force_login(self.staff)

        response = self.client.post(
            self.url,
            {
                "action": "test_email_credential",
                "user": self.user.pk,
                "recipient": "monitor@greenacres.info",
                "body": "Edited credential test body.",
            },
        )

        self.assertEqual(response.status_code, 200)
        mock_get_connection.assert_called_once_with(
            username="operator@greenacres.info",
            password="operator-app-password",
            fail_silently=False,
        )
        self.assertEqual(mock_send_mail.call_args.kwargs["connection"], connection)
        self.assertEqual(
            mock_send_mail.call_args.args[2], "operator@greenacres.info"
        )
        self.assertEqual(
            mock_send_mail.call_args.args[3], ["monitor@greenacres.info"]
        )
        self.assertEqual(mock_send_mail.call_args.args[1], "Edited credential test body.")
        credential.refresh_from_db()
        self.assertIsNotNone(credential.last_success_at)
        self.assertEqual(credential.last_error, "")

    @patch("inventory.services.operational_email.get_connection")
    @patch("inventory.services.operational_email.send_mail")
    def test_staff_can_send_sold_shed_workflow_test_for_selected_user(
        self, mock_send_mail, mock_get_connection
    ):
        mock_send_mail.return_value = 1
        credential = UserEmailCredential.objects.create(
            user=self.user,
            sender_email="operator@greenacres.info",
            is_enabled=True,
        )
        credential.set_app_password("operator-app-password")
        credential.save()
        self.client.force_login(self.staff)

        response = self.client.post(
            self.url,
            {
                "action": "test_sold_shed_email_credential",
                "user": self.user.pk,
                "recipient": "monitor@greenacres.info",
                "body": "This body is ignored for the sold-shed workflow test.",
            },
        )

        self.assertEqual(response.status_code, 200)
        mock_get_connection.assert_any_call(
            username="operator@greenacres.info",
            password="operator-app-password",
            fail_silently=False,
        )
        self.assertEqual(mock_send_mail.call_count, 2)
        recipients = [call.args[3][0] for call in mock_send_mail.call_args_list]
        self.assertEqual(recipients, ["jacob@greenacres.info", "monitor@greenacres.info"])
        self.assertEqual(mock_send_mail.call_args_list[0].args[2], "operator@greenacres.info")
        self.assertIn("TEST-SOLD", mock_send_mail.call_args_list[0].args[0])
        self.assertIn("TEST EMAIL - do not update", mock_send_mail.call_args_list[0].args[1])
        self.assertIn("We've sold shed TEST-SOLD", mock_send_mail.call_args_list[0].args[1])
        self.assertContains(
            response,
            (
                "SMTP server accepted 2 sold-shed workflow test message(s) to "
                "jacob@greenacres.info, monitor@greenacres.info."
            ),
        )

    @patch(
        "inventory.services.operational_email.send_mail",
        side_effect=smtplib.SMTPAuthenticationError(535, b"5.7.8 Bad credentials"),
    )
    def test_staff_test_send_records_visible_smtp_failure(self, mock_send_mail):
        credential = UserEmailCredential.objects.create(
            user=self.user,
            sender_email="operator@greenacres.info",
            is_enabled=True,
        )
        credential.set_app_password("operator-app-password")
        credential.save()
        self.client.force_login(self.staff)

        response = self.client.post(
            self.url,
            {
                "action": "test_email_credential",
                "user": self.user.pk,
                "recipient": "monitor@greenacres.info",
                "body": "Edited credential failure body.",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "SMTP 535")
        self.assertContains(response, "5.7.8 Bad credentials")
        credential.refresh_from_db()
        self.assertIsNotNone(credential.last_failure_at)
        self.assertIn("SMTP 535", credential.last_error)
        mock_send_mail.assert_called_once()

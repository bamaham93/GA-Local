import smtplib
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import UserEmailCredential, UserEmailCredentialSettings
from inventory.models import NotificationDelivery, OperationalEmailAttempt

User = get_user_model()
CREDENTIAL_TEST_KEY = "_V-oWUaqFi7Mhm2vNA5fWTyEI21Ni9FlMx7YKvz1R-0="


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    EMAIL_HOST="smtp.gmail.com",
    EMAIL_PORT=587,
    EMAIL_USE_TLS=True,
    EMAIL_HOST_USER="",
    EMAIL_HOST_PASSWORD="",
    DEFAULT_FROM_EMAIL="webmaster@localhost",
    CROSSCUT_CREDENTIAL_ENCRYPTION_KEY=CREDENTIAL_TEST_KEY,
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

    def _create_smtp_credential(
        self,
        *,
        user=None,
        sender_email="staff@greenacres.info",
        app_password="staff-app-password",
        is_enabled=True,
    ):
        credential = UserEmailCredential.objects.create(
            user=user or self.staff,
            sender_email=sender_email,
            is_enabled=is_enabled,
        )
        if app_password:
            credential.set_app_password(app_password)
            credential.save()
        return credential

    def _set_global_smtp_user(self, user):
        settings_obj = UserEmailCredentialSettings.load()
        settings_obj.global_smtp_user = user
        settings_obj.save()

    def test_requires_login(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response["Location"])

    def test_requires_staff(self):
        self.client.force_login(self.non_staff)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)

    def test_get_renders_preview_and_backend_status(self):
        self._create_smtp_credential()
        self.client.force_login(self.staff)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "SMTP Email Test")
        self.assertContains(response, "Jacob@greenacres.info")
        self.assertContains(response, "staff@greenacres.info")
        self.assertContains(response, "CrossCut SMTP test - test -")
        self.assertContains(response, "CrossCut SMTP delivery is working.")
        self.assertContains(response, "smtp.gmail.com")
        self.assertContains(response, "Configured")
        self.assertContains(response, "Current user")
        self.assertContains(response, 'name="recipient"')
        self.assertNotContains(response, 'name="from_email"')
        self.assertContains(response, 'name="body"')
        self.assertContains(response, "SMTP email HTML preview")
        self.assertContains(response, "SMTP Delivery Test")
        self.assertContains(response, "HTML Source")
        self.assertContains(response, 'id="smtp-test-html-preview"')
        self.assertContains(response, 'id="smtp-test-html-source"')
        self.assertContains(response, "renderHtmlWithMessage")
        self.assertContains(response, "attachShadow")
        self.assertContains(response, "messageInput.addEventListener")
        self.assertNotContains(response, "EMAIL_HOST_USER")
        self.assertNotContains(response, "EMAIL_HOST_PASSWORD")

    def test_get_shows_db_credential_warning_when_user_and_global_missing(self):
        self.client.force_login(self.staff)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "SMTP credential missing")
        self.assertContains(response, "No SMTP credential is saved for your account.")
        self.assertContains(response, "No global SMTP fallback user is configured")
        self.assertContains(response, "Open SMTP Credentials")
        self.assertContains(response, "Open Global Settings")
        self.assertNotContains(response, "SMTP Username missing")
        self.assertNotContains(response, "Google App Password missing")
        self.assertNotContains(response, "EMAIL_HOST_USER")
        self.assertNotContains(response, "EMAIL_HOST_PASSWORD")

    def test_get_uses_global_fallback_credential(self):
        fallback_user = User.objects.create_user(
            username="global-smtp",
            email="global-smtp@greenacres.info",
            password="pw",
        )
        self._create_smtp_credential(
            user=fallback_user,
            sender_email="global-smtp@greenacres.info",
            app_password="global-app-password",
        )
        self._set_global_smtp_user(fallback_user)
        self.client.force_login(self.staff)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "global-smtp@greenacres.info")
        self.assertContains(response, "Global fallback user")
        self.assertContains(response, "global-smtp")

    @patch("inventory.services.operational_email.get_connection")
    @patch("inventory.services.operational_email.send_mail")
    def test_post_uses_current_user_before_global_fallback(
        self, mock_send_mail, mock_get_connection
    ):
        mock_send_mail.return_value = 1
        self._create_smtp_credential(
            sender_email="staff@greenacres.info",
            app_password="staff-app-password",
        )
        fallback_user = User.objects.create_user(
            username="global-smtp",
            email="global-smtp@greenacres.info",
            password="pw",
        )
        self._create_smtp_credential(
            user=fallback_user,
            sender_email="global-smtp@greenacres.info",
            app_password="global-app-password",
        )
        self._set_global_smtp_user(fallback_user)
        self.client.force_login(self.staff)

        response = self.client.post(
            self.url,
            {
                "recipient": "monitor@greenacres.info",
                "body": "Edited CrossCut SMTP test body.",
            },
        )

        self.assertEqual(response.status_code, 200)
        mock_get_connection.assert_called_once_with(
            username="staff@greenacres.info",
            password="staff-app-password",
            fail_silently=False,
        )
        self.assertEqual(mock_send_mail.call_args.args[2], "staff@greenacres.info")

    def test_post_sends_preview_email(self):
        self._create_smtp_credential()
        self.client.force_login(self.staff)

        response = self.client.post(
            self.url,
            {
                "recipient": "custom-recipient@greenacres.info",
                "body": "Edited CrossCut SMTP test body.",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        sent = mail.outbox[0]
        self.assertIn("CrossCut SMTP test - test -", sent.subject)
        self.assertEqual(sent.from_email, "staff@greenacres.info")
        self.assertEqual(sent.to, ["custom-recipient@greenacres.info"])
        self.assertEqual(sent.body, "Edited CrossCut SMTP test body.")
        self.assertEqual(len(sent.alternatives), 1)
        html_body, mimetype = sent.alternatives[0]
        self.assertEqual(mimetype, "text/html")
        self.assertIn("CrossCut", html_body)
        self.assertIn("Edited CrossCut SMTP test body.", html_body)
        self.assertContains(response, "SMTP server accepted 1 message(s)")
        self.assertContains(response, "custom-recipient@greenacres.info")
        attempt = OperationalEmailAttempt.objects.get(
            log_label="CrossCut SMTP test email"
        )
        self.assertEqual(attempt.status, OperationalEmailAttempt.Status.SENT)
        self.assertEqual(attempt.recipient, "custom-recipient@greenacres.info")
        self.assertEqual(attempt.from_email, "staff@greenacres.info")
        self.assertEqual(attempt.smtp_username, "staff@greenacres.info")
        self.assertEqual(attempt.sent_count, 1)
        self.assertEqual(attempt.error, "")

    @override_settings(CROSSCUT_DISCOVERY_ENV="development")
    def test_post_appends_dev_to_subject_in_development(self):
        self._create_smtp_credential()
        self.client.force_login(self.staff)

        response = self.client.post(
            self.url,
            {
                "recipient": "custom-recipient@greenacres.info",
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

    def test_post_requires_configured_db_credential(self):
        self.client.force_login(self.staff)

        response = self.client.post(
            self.url,
            {
                "recipient": "monitor@greenacres.info",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 0)
        self.assertContains(response, "No SMTP credential is saved for your account.")
        attempt = OperationalEmailAttempt.objects.get(
            log_label="CrossCut SMTP test email"
        )
        self.assertEqual(attempt.status, OperationalEmailAttempt.Status.FAILED)
        self.assertEqual(attempt.recipient, "monitor@greenacres.info")
        self.assertEqual(attempt.error_type, "CredentialConfigurationError")
        self.assertIn("No SMTP credential is saved", attempt.error)

    @patch(
        "inventory.services.operational_email.send_mail",
        side_effect=RuntimeError("SMTP unavailable"),
    )
    def test_post_shows_send_failure(self, mock_send_mail):
        credential = self._create_smtp_credential()
        self.client.force_login(self.staff)

        response = self.client.post(
            self.url,
            {
                "recipient": "monitor@greenacres.info",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "SMTP test email failed: SMTP unavailable")
        self.assertContains(response, "SMTP unavailable")
        credential.refresh_from_db()
        self.assertIn("SMTP test email failed", credential.last_error)
        attempt = OperationalEmailAttempt.objects.get(
            log_label="CrossCut SMTP test email"
        )
        self.assertEqual(attempt.status, OperationalEmailAttempt.Status.FAILED)
        self.assertEqual(attempt.recipient, "monitor@greenacres.info")
        self.assertEqual(attempt.error_type, "RuntimeError")
        self.assertIn("SMTP unavailable", attempt.error)
        mock_send_mail.assert_called_once()

    @patch(
        "inventory.services.operational_email.send_mail",
        side_effect=smtplib.SMTPAuthenticationError(535, b"5.7.8 Bad credentials"),
    )
    def test_post_shows_smtp_error_code(self, mock_send_mail):
        self._create_smtp_credential()
        self.client.force_login(self.staff)

        response = self.client.post(
            self.url,
            {
                "recipient": "monitor@greenacres.info",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "SMTP 535")
        self.assertContains(response, "5.7.8 Bad credentials")
        attempt = OperationalEmailAttempt.objects.get(
            log_label="CrossCut SMTP test email"
        )
        self.assertEqual(attempt.status, OperationalEmailAttempt.Status.FAILED)
        self.assertEqual(attempt.error_type, "SMTPAuthenticationError")
        self.assertEqual(attempt.smtp_code, "535")
        self.assertIn("5.7.8 Bad credentials", attempt.smtp_error)
        mock_send_mail.assert_called_once()

    @patch("inventory.services.operational_email.get_connection")
    @patch("inventory.services.operational_email.send_mail")
    def test_post_uses_db_credential_connection(
        self, mock_send_mail, mock_get_connection
    ):
        mock_send_mail.return_value = 1
        self._create_smtp_credential()
        connection = mock_get_connection.return_value
        self.client.force_login(self.staff)

        response = self.client.post(
            self.url,
            {
                "recipient": "monitor@greenacres.info",
                "body": "Edited CrossCut SMTP test body.",
            },
        )

        self.assertEqual(response.status_code, 200)
        mock_get_connection.assert_called_once_with(
            username="staff@greenacres.info",
            password="staff-app-password",
            fail_silently=False,
        )
        self.assertEqual(mock_send_mail.call_args.kwargs["connection"], connection)
        self.assertEqual(mock_send_mail.call_args.args[2], "staff@greenacres.info")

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
        attempt = OperationalEmailAttempt.objects.get(log_label="Runtime test")
        self.assertEqual(attempt.status, OperationalEmailAttempt.Status.FAILED)
        self.assertEqual(attempt.smtp_username, "runtime@greenacres.info")
        self.assertIn("SMTP unavailable", attempt.error)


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
        mock_get_connection.assert_called_once_with(
            username="operator@greenacres.info",
            password="operator-app-password",
            fail_silently=False,
        )
        mock_send_mail.assert_called_once()
        self.assertEqual(
            mock_send_mail.call_args.args[3],
            ["jacob@greenacres.info", "monitor@greenacres.info"],
        )
        self.assertEqual(mock_send_mail.call_args.args[2], "operator@greenacres.info")
        self.assertIn("TEST-SOLD", mock_send_mail.call_args.args[0])
        self.assertIn("TEST EMAIL - do not update", mock_send_mail.call_args.args[1])
        self.assertIn("We've sold shed TEST-SOLD", mock_send_mail.call_args.args[1])
        self.assertContains(
            response,
            (
                "SMTP server accepted the sold-shed workflow test email to "
                "jacob@greenacres.info, monitor@greenacres.info."
            ),
        )

    @patch("inventory.services.operational_email.get_connection")
    @patch("inventory.services.operational_email.send_mail")
    def test_staff_can_send_sold_shed_workflow_test_with_global_fallback(
        self, mock_send_mail, mock_get_connection
    ):
        mock_send_mail.return_value = 1
        fallback_user = User.objects.create_user(
            username="global-smtp",
            email="global-smtp@greenacres.info",
            password="pw",
        )
        credential = UserEmailCredential.objects.create(
            user=fallback_user,
            sender_email="global-smtp@greenacres.info",
            is_enabled=True,
        )
        credential.set_app_password("global-app-password")
        credential.save()
        settings_obj = UserEmailCredentialSettings.load()
        settings_obj.global_smtp_user = fallback_user
        settings_obj.save()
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
        mock_get_connection.assert_called_once_with(
            username="global-smtp@greenacres.info",
            password="global-app-password",
            fail_silently=False,
        )
        mock_send_mail.assert_called_once()
        self.assertEqual(mock_send_mail.call_args.args[2], "global-smtp@greenacres.info")
        self.assertEqual(
            mock_send_mail.call_args.args[3],
            ["jacob@greenacres.info", "monitor@greenacres.info"],
        )
        self.assertContains(
            response,
            (
                "SMTP server accepted the sold-shed workflow test email to "
                "jacob@greenacres.info, monitor@greenacres.info."
            ),
        )

    @patch("webtools.views.send_sold_shed_ntfy_test")
    def test_staff_can_send_ntfy_test(self, send_ntfy_test):
        send_ntfy_test.return_value = NotificationDelivery(
            event_type=NotificationDelivery.EventType.SHED_SOLD,
            channel=NotificationDelivery.Channel.NTFY,
            status=NotificationDelivery.Status.SENT,
            target="crosscut_shed_notify",
        )
        self.client.force_login(self.staff)

        response = self.client.post(
            self.url,
            {
                "action": "test_sold_shed_ntfy",
                "user": self.user.pk,
            },
        )

        self.assertEqual(response.status_code, 200)
        send_ntfy_test.assert_called_once_with()
        self.assertContains(
            response,
            "TEST ntfy notification sent to crosscut_shed_notify.",
        )

    def test_staff_email_credentials_page_shows_ntfy_test_button(self):
        self.client.force_login(self.staff)

        response = self.client.get(self.url)

        self.assertContains(response, "Send NTFY Test")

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

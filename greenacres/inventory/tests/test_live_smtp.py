import os
import unittest

from django.contrib.auth.models import User
from django.test import TestCase, override_settings

from accounts.models import UserEmailCredential, UserEmailCredentialSettings
from inventory.models import OperationalEmailAttempt
from inventory.services.operational_notifications import (
    send_sold_shed_workflow_test_email,
)


CREDENTIAL_TEST_KEY = "_V-oWUaqFi7Mhm2vNA5fWTyEI21Ni9FlMx7YKvz1R-0="
LIVE_SMTP_ENABLED = os.environ.get("CROSSCUT_LIVE_SMTP_TEST") == "1"
LIVE_SMTP_USERNAME = os.environ.get("CROSSCUT_LIVE_SMTP_USERNAME", "").strip()
LIVE_SMTP_APP_PASSWORD = "".join(
    os.environ.get("CROSSCUT_LIVE_SMTP_APP_PASSWORD", "").split()
)


@unittest.skipUnless(
    LIVE_SMTP_ENABLED and LIVE_SMTP_USERNAME and LIVE_SMTP_APP_PASSWORD,
    (
        "Set CROSSCUT_LIVE_SMTP_TEST=1, CROSSCUT_LIVE_SMTP_USERNAME, and "
        "CROSSCUT_LIVE_SMTP_APP_PASSWORD to send the live SMTP regression email."
    ),
)
@override_settings(
    CROSSCUT_CREDENTIAL_ENCRYPTION_KEY=CREDENTIAL_TEST_KEY,
    CROSSCUT_DISCOVERY_ENV="production",
    EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend",
    EMAIL_HOST="smtp.gmail.com",
    EMAIL_PORT=587,
    EMAIL_USE_TLS=True,
    EMAIL_TIMEOUT=20,
)
class LiveSmtpOperationalEmailTests(TestCase):
    def test_sold_shed_workflow_test_sends_live_email_to_jacob(self):
        actor = User.objects.create_user(
            username="other-account",
            email="other-account@greenacres.info",
            password="test",
        )
        global_user = User.objects.create_user(
            username="live-global-smtp",
            email=LIVE_SMTP_USERNAME,
            password="test",
        )
        credential = UserEmailCredential.objects.create(
            user=global_user,
            sender_email=LIVE_SMTP_USERNAME,
            is_enabled=True,
        )
        credential.set_app_password(LIVE_SMTP_APP_PASSWORD)
        credential.save()
        settings_obj = UserEmailCredentialSettings.load()
        settings_obj.global_smtp_user = global_user
        settings_obj.save()

        result = send_sold_shed_workflow_test_email(user=actor, extra_targets=[])

        self.assertTrue(result["accepted"], result["message"])
        self.assertEqual(result["targets"], ["jacob@greenacres.info"])
        self.assertEqual(result["sender_source"], "global")
        attempt = OperationalEmailAttempt.objects.get(
            log_label="CrossCut sold-shed SMTP workflow test email"
        )
        self.assertEqual(attempt.status, OperationalEmailAttempt.Status.SENT)
        self.assertEqual(attempt.recipient, "jacob@greenacres.info")
        self.assertEqual(attempt.smtp_username, LIVE_SMTP_USERNAME)
        self.assertTrue(attempt.subject.startswith("TEST EMAIL - "))
        self.assertIn("TEST-SOLD", attempt.subject)

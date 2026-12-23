from datetime import date
from io import StringIO
import smtplib
from unittest.mock import Mock, patch

from cryptography.fernet import Fernet
from django.contrib.auth.models import User
from django.contrib.messages import get_messages
from django.core import mail
from django.core.management import call_command
from django.core.management.base import CommandError
from django.conf import settings
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import UserEmailCredential, UserEmailCredentialSettings
from inventory.models import (
    NotificationDelivery,
    OperationalEmailAttempt,
    Shed,
    TruckLoad,
)
from notifications.models import RecipientList, RecipientListMember
from inventory.services.operational_notifications import (
    notify_load_received,
    resend_sold_shed_email_from_attempt,
    send_sold_shed_native_email,
    send_sold_shed_workflow_test_email,
)


CREDENTIAL_TEST_KEY = Fernet.generate_key().decode("utf-8")
SOLD_SHED_RECIPIENT = "Jacob@greenacres.info"

NTFY_SETTINGS = {
    "FEATURE_FLAGS": {
        "ntfy_shed_sold_notifications": True,
        "ntfy_load_received_notifications": True,
    },
    "NTFY_SERVER_URL": "https://ntfy.example.test",
    "NTFY_TOPIC": "crosscut_shed_notify",
    "NTFY_TOKEN": "test-token",
    "NTFY_TIMEOUT_SECONDS": 2,
}


def successful_response():
    response = Mock()
    response.raise_for_status.return_value = None
    return response


@override_settings(CROSSCUT_CREDENTIAL_ENCRYPTION_KEY=CREDENTIAL_TEST_KEY)
class ShedSoldNotificationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="notify-user", password="test")
        self.client.force_login(self.user)
        self.shed = Shed.objects.create(
            serial="NTFY-SHED-1",
            width=Shed.Width.W10,
            length=Shed.Length.L16,
            style=Shed.Style.MONTEREY,
            siding_painted=True,
            status=Shed.Status.INVENTORY,
        )
        RecipientListMember.objects.update_or_create(
            recipient_list=RecipientList.objects.get(slug="sold-shed"),
            email=SOLD_SHED_RECIPIENT,
            defaults={"name": "Jacob"},
        )

    def _create_smtp_credential(
        self,
        user,
        *,
        sender_email="user-sender@greenacres.info",
        app_password="user app password",
        is_enabled=True,
    ):
        credential = UserEmailCredential(
            user=user,
            sender_email=sender_email,
            is_enabled=is_enabled,
        )
        credential.set_app_password(app_password)
        credential.save()
        return credential

    def _set_global_smtp_user(self, user):
        settings_obj = UserEmailCredentialSettings.load()
        settings_obj.global_smtp_user = user
        settings_obj.save()
        return settings_obj

    @override_settings(**NTFY_SETTINGS)
    @patch("inventory.services.operational_notifications.requests.post")
    def test_sold_email_trigger_sends_email_body_to_ntfy_with_low_priority(self, post):
        post.return_value = successful_response()
        self.shed.customer_code = "CUSTOMER-123"
        self.shed.status = Shed.Status.SOLD
        self.shed.save()
        event_key = self.shed._sale_notification_event_key

        post.assert_not_called()
        send_sold_shed_native_email(event_key, self.shed, user=self.user)

        post.assert_called_once()
        args, kwargs = post.call_args
        self.assertEqual(args[0], "https://ntfy.example.test/crosscut_shed_notify")
        self.assertEqual(kwargs["headers"]["Title"], "NTFY-SHED-1 Monterey 10x16")
        self.assertEqual(kwargs["headers"]["Priority"], "low")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer test-token")
        body = kwargs["data"].decode("utf-8")
        self.assertIn("We've sold shed NTFY-SHED-1", body)
        self.assertIn("Customer Code: CUSTOMER-123", body)
        self.assertIn("Size / Style: 10x16 Monterey", body)
        self.assertIn("Website Listing: Not on website", body)
        delivery = NotificationDelivery.objects.get(
            event_type=NotificationDelivery.EventType.SHED_SOLD,
            channel=NotificationDelivery.Channel.NTFY,
        )
        self.assertEqual(delivery.status, NotificationDelivery.Status.SENT)

        self.shed.notes = "ordinary edit"
        self.shed.save(update_fields=["notes"])
        self.assertEqual(post.call_count, 1)
        self.assertEqual(
            NotificationDelivery.objects.filter(
                event_type=NotificationDelivery.EventType.SHED_SOLD,
                channel=NotificationDelivery.Channel.NTFY,
            ).count(),
            1,
        )

    @override_settings(
        FEATURE_FLAGS={"ntfy_shed_sold_notifications": True},
        NTFY_TOKEN="",
        NTFY_TIMEOUT_SECONDS=2,
    )
    @patch("inventory.services.operational_notifications.requests.post")
    def test_enabled_channel_uses_configured_crosscut_ntfy_defaults(self, post):
        post.return_value = successful_response()
        self.shed.customer_code = "CUSTOMER-123"
        self.shed.status = Shed.Status.SOLD
        self.shed.save()
        send_sold_shed_native_email(
            self.shed._sale_notification_event_key,
            self.shed,
            user=self.user,
        )

        post.assert_called_once()
        args, kwargs = post.call_args
        self.assertEqual(
            args[0],
            "https://notify.jacob-mcgowin.us/crosscut_shed_notify",
        )
        self.assertNotIn("Authorization", kwargs["headers"])
        delivery = NotificationDelivery.objects.get(
            event_type=NotificationDelivery.EventType.SHED_SOLD,
            channel=NotificationDelivery.Channel.NTFY,
        )
        self.assertEqual(delivery.target, "crosscut_shed_notify")
        self.assertEqual(delivery.status, NotificationDelivery.Status.SENT)

    @override_settings(
        **NTFY_SETTINGS,
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    )
    @patch("inventory.services.operational_notifications.requests.post")
    def test_ntfy_failure_does_not_block_sale_or_email_channel(self, post):
        post.side_effect = RuntimeError("ntfy unavailable")
        self._create_smtp_credential(
            self.user, sender_email="notify-user@greenacres.info"
        )

        response = self.client.post(
            reverse("sell_shed", args=[self.shed.pk]),
            {"customer_code": "ABC123"},
        )

        self.assertEqual(response.status_code, 200)
        self.shed.refresh_from_db()
        self.assertEqual(self.shed.status, Shed.Status.SOLD)
        deliveries = {
            item.channel: item
            for item in NotificationDelivery.objects.filter(
                event_type=NotificationDelivery.EventType.SHED_SOLD
            )
        }
        self.assertEqual(
            deliveries[NotificationDelivery.Channel.NTFY].status,
            NotificationDelivery.Status.FAILED,
        )
        self.assertEqual(
            deliveries[NotificationDelivery.Channel.EMAIL].status,
            NotificationDelivery.Status.SENT,
        )
        self.assertEqual(
            deliveries[NotificationDelivery.Channel.EMAIL].target,
            SOLD_SHED_RECIPIENT,
        )
        self.assertNotIn("compose_url", response.json())

    @override_settings(
        CROSSCUT_DISCOVERY_ENV="development",
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    )
    def test_sold_shed_native_email_sends_to_admin_recipients(self):
        self._create_smtp_credential(
            self.user, sender_email="notify-user@greenacres.info"
        )

        response = self.client.post(
            reverse("sell_shed", args=[self.shed.pk]),
            {"customer_code": "ABC123"},
        )

        self.assertEqual(response.status_code, 200)
        self.shed.refresh_from_db()
        self.assertEqual(self.shed.status, Shed.Status.SOLD)
        data = response.json()
        self.assertNotIn("compose_url", data)
        self.assertEqual(data["native_email"]["target"], SOLD_SHED_RECIPIENT)
        self.assertEqual(data["native_email"]["targets"], [SOLD_SHED_RECIPIENT])
        self.assertTrue(data["native_email"]["accepted"])

        self.assertEqual(len(mail.outbox), 1)
        sent = mail.outbox[0]
        self.assertEqual(sent.from_email, "notify-user@greenacres.info")
        self.assertEqual(sent.to, [SOLD_SHED_RECIPIENT])
        self.assertTrue(sent.subject.endswith(" DEV"))
        self.assertIn("We've sold shed NTFY-SHED-1", sent.body)
        self.assertEqual(len(sent.alternatives), 1)
        html_body, mimetype = sent.alternatives[0]
        self.assertEqual(mimetype, "text/html")
        self.assertNotIn("Sold Shed Notification", html_body)
        self.assertNotIn(
            "Please update the website and marketing workflow for this sold shed.",
            html_body,
        )
        self.assertNotIn(">Website Listing<", html_body)
        self.assertIn("We've sold shed NTFY-SHED-1", html_body)
        self.assertIn("<th>Serial</th>", html_body)
        self.assertIn("<th>Customer Code</th>", html_body)
        self.assertIn("<th>Size / Style</th>", html_body)
        self.assertIn("<td>NTFY-SHED-1</td>", html_body)
        self.assertIn("<td>ABC123</td>", html_body)
        self.assertIn("<td>10x16 Monterey</td>", html_body)

        delivery = NotificationDelivery.objects.get(
            event_type=NotificationDelivery.EventType.SHED_SOLD,
            channel=NotificationDelivery.Channel.EMAIL,
        )
        self.assertEqual(delivery.status, NotificationDelivery.Status.SENT)
        self.assertEqual(delivery.target, SOLD_SHED_RECIPIENT)
        attempt = OperationalEmailAttempt.objects.get(
            log_label="CrossCut sold-shed SMTP email"
        )
        self.assertEqual(attempt.status, OperationalEmailAttempt.Status.SENT)
        self.assertEqual(attempt.recipient, SOLD_SHED_RECIPIENT)
        self.assertEqual(attempt.from_email, "notify-user@greenacres.info")
        self.assertEqual(attempt.sent_count, 1)
        self.assertEqual(attempt.error, "")
        self.assertEqual(attempt.details["shed_id"], self.shed.pk)
        self.assertEqual(attempt.details["shed_serial"], "NTFY-SHED-1")

    def test_sold_shed_native_email_uses_actor_smtp_credential(self):
        self._create_smtp_credential(
            self.user, sender_email="user-sender@greenacres.info"
        )
        RecipientListMember.objects.update_or_create(
            recipient_list=RecipientList.objects.get(slug="sold-shed"),
            email="replyall@greenacres.info",
            defaults={"name": "Reply All"},
        )
        connection = object()

        with (
            patch(
                "inventory.services.operational_email.get_connection",
                return_value=connection,
            ) as get_connection,
            patch(
                "inventory.services.operational_email.send_mail", return_value=1
            ) as send_mail,
        ):
            response = self.client.post(
                reverse("sell_shed", args=[self.shed.pk]),
                {"customer_code": "ABC123"},
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["native_email"]["sender_source"], "user")
        self.assertTrue(data["native_email"]["accepted"])
        self.assertEqual(
            data["native_email"]["targets"],
            [SOLD_SHED_RECIPIENT, "replyall@greenacres.info"],
        )
        get_connection.assert_called_once_with(
            username="user-sender@greenacres.info",
            password="user app password",
            fail_silently=False,
        )
        send_mail.assert_called_once()
        self.assertEqual(send_mail.call_args.args[2], "user-sender@greenacres.info")
        self.assertEqual(
            send_mail.call_args.args[3],
            [SOLD_SHED_RECIPIENT, "replyall@greenacres.info"],
        )
        self.assertIs(send_mail.call_args.kwargs["connection"], connection)

        delivery = NotificationDelivery.objects.get(
            event_type=NotificationDelivery.EventType.SHED_SOLD,
            channel=NotificationDelivery.Channel.EMAIL,
        )
        self.assertEqual(delivery.status, NotificationDelivery.Status.SENT)
        self.assertEqual(
            delivery.target,
            "Jacob@greenacres.info, replyall@greenacres.info",
        )

    def test_sold_shed_native_email_uses_global_user_when_actor_credential_disabled(
        self,
    ):
        self._create_smtp_credential(
            self.user,
            sender_email="user-sender@greenacres.info",
            is_enabled=False,
        )
        global_user = User.objects.create_user(username="global-smtp", password="test")
        self._create_smtp_credential(
            global_user,
            sender_email="global-sender@greenacres.info",
            app_password="global app password",
        )
        self._set_global_smtp_user(global_user)
        connection = object()

        with (
            patch(
                "inventory.services.operational_email.get_connection",
                return_value=connection,
            ) as get_connection,
            patch(
                "inventory.services.operational_email.send_mail", return_value=1
            ) as send_mail,
        ):
            response = self.client.post(
                reverse("sell_shed", args=[self.shed.pk]),
                {"customer_code": "ABC123"},
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["native_email"]["sender_source"], "global")
        self.assertTrue(data["native_email"]["accepted"])
        get_connection.assert_called_once_with(
            username="global-sender@greenacres.info",
            password="global app password",
            fail_silently=False,
        )
        send_mail.assert_called_once()
        self.assertEqual(send_mail.call_args.args[2], "global-sender@greenacres.info")

    def test_sold_shed_native_email_uses_actor_before_global_fallback(self):
        self._create_smtp_credential(
            self.user,
            sender_email="user-sender@greenacres.info",
            app_password="user app password",
        )
        global_user = User.objects.create_user(username="global-smtp", password="test")
        self._create_smtp_credential(
            global_user,
            sender_email="global-sender@greenacres.info",
            app_password="global app password",
        )
        self._set_global_smtp_user(global_user)
        connection = object()

        with (
            patch(
                "inventory.services.operational_email.get_connection",
                return_value=connection,
            ) as get_connection,
            patch(
                "inventory.services.operational_email.send_mail", return_value=1
            ) as send_mail,
        ):
            response = self.client.post(
                reverse("sell_shed", args=[self.shed.pk]),
                {"customer_code": "ABC123"},
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["native_email"]["sender_source"], "user")
        self.assertTrue(data["native_email"]["accepted"])
        get_connection.assert_called_once_with(
            username="user-sender@greenacres.info",
            password="user app password",
            fail_silently=False,
        )
        send_mail.assert_called_once()
        self.assertEqual(send_mail.call_args.args[2], "user-sender@greenacres.info")

    @patch(
        "inventory.services.operational_email.send_mail",
        side_effect=smtplib.SMTPAuthenticationError(535, b"5.7.8 Bad credentials"),
    )
    def test_sold_shed_native_failure_warns_and_does_not_block_sale(self, send_mail):
        self._create_smtp_credential(
            self.user, sender_email="notify-user@greenacres.info"
        )

        response = self.client.post(
            reverse("sell_shed", args=[self.shed.pk]),
            {"customer_code": "ABC123"},
        )

        self.assertEqual(response.status_code, 200)
        self.shed.refresh_from_db()
        self.assertEqual(self.shed.status, Shed.Status.SOLD)
        data = response.json()
        self.assertNotIn("compose_url", data)
        self.assertFalse(data["native_email"]["accepted"])
        self.assertIn("SMTP 535", data["native_email"]["message"])
        send_mail.assert_called_once()

        delivery = NotificationDelivery.objects.get(
            event_type=NotificationDelivery.EventType.SHED_SOLD,
            channel=NotificationDelivery.Channel.EMAIL,
        )
        self.assertEqual(delivery.status, NotificationDelivery.Status.FAILED)
        self.assertEqual(delivery.target, SOLD_SHED_RECIPIENT)
        self.assertIn("SMTP 535", delivery.error)
        attempt = OperationalEmailAttempt.objects.get(
            log_label="CrossCut sold-shed SMTP email"
        )
        self.assertEqual(attempt.status, OperationalEmailAttempt.Status.FAILED)
        self.assertEqual(attempt.recipient, SOLD_SHED_RECIPIENT)
        self.assertEqual(attempt.error_type, "SMTPAuthenticationError")
        self.assertEqual(attempt.smtp_code, "535")
        self.assertIn("5.7.8 Bad credentials", attempt.smtp_error)
        self.assertIn("SMTP 535", attempt.error)
        messages = [str(message) for message in get_messages(response.wsgi_request)]
        self.assertTrue(
            any(
                "Shed was marked sold, but the native SMTP email failed" in message
                for message in messages
            )
        )

    @patch("inventory.services.operational_email.send_mail")
    def test_sold_shed_native_email_fails_without_user_or_global_credential(
        self, send_mail
    ):
        response = self.client.post(
            reverse("sell_shed", args=[self.shed.pk]),
            {"customer_code": "ABC123"},
        )

        self.assertEqual(response.status_code, 200)
        self.shed.refresh_from_db()
        self.assertEqual(self.shed.status, Shed.Status.SOLD)
        data = response.json()
        self.assertFalse(data["native_email"]["accepted"])
        self.assertEqual(data["native_email"]["sender_source"], "global")
        self.assertIn("No SMTP credential is saved", data["native_email"]["message"])
        self.assertIn("No global SMTP fallback user", data["native_email"]["message"])
        send_mail.assert_not_called()

        delivery = NotificationDelivery.objects.get(
            event_type=NotificationDelivery.EventType.SHED_SOLD,
            channel=NotificationDelivery.Channel.EMAIL,
        )
        self.assertEqual(delivery.status, NotificationDelivery.Status.FAILED)
        self.assertIn("No SMTP credential is saved", delivery.error)
        attempt = OperationalEmailAttempt.objects.get(
            log_label="CrossCut sold-shed SMTP email"
        )
        self.assertEqual(attempt.status, OperationalEmailAttempt.Status.FAILED)
        self.assertEqual(attempt.recipient, SOLD_SHED_RECIPIENT)
        self.assertEqual(attempt.error_type, "CredentialConfigurationError")
        self.assertIn("No SMTP credential is saved", attempt.error)

    @override_settings(**NTFY_SETTINGS)
    @patch("inventory.services.operational_notifications.requests.post")
    def test_resend_sold_shed_email_from_attempt_uses_actor_before_global_fallback(
        self,
        post,
    ):
        post.return_value = successful_response()
        attempt = OperationalEmailAttempt.objects.create(
            log_label="CrossCut sold-shed SMTP email",
            status=OperationalEmailAttempt.Status.FAILED,
            subject="NTFY-SHED-1 Monterey 10x16",
            from_email="old-sender@greenacres.info",
            recipient=SOLD_SHED_RECIPIENT,
            smtp_username="old-sender@greenacres.info",
            error="SMTP 535: old credentials failed",
            details={"shed_id": self.shed.pk, "shed_serial": self.shed.serial},
        )
        self._create_smtp_credential(
            self.user,
            sender_email="user-sender@greenacres.info",
            app_password="user app password",
        )
        global_user = User.objects.create_user(username="global-smtp", password="test")
        self._create_smtp_credential(
            global_user,
            sender_email="global-sender@greenacres.info",
            app_password="global app password",
        )
        self._set_global_smtp_user(global_user)
        connection = object()

        with (
            patch(
                "inventory.services.operational_email.get_connection",
                return_value=connection,
            ) as get_connection,
            patch(
                "inventory.services.operational_email.send_mail", return_value=1
            ) as send_mail,
        ):
            result = resend_sold_shed_email_from_attempt(attempt, user=self.user)

        self.assertTrue(result["accepted"])
        self.assertEqual(result["target"], SOLD_SHED_RECIPIENT)
        get_connection.assert_called_once_with(
            username="user-sender@greenacres.info",
            password="user app password",
            fail_silently=False,
        )
        send_mail.assert_called_once()
        self.assertEqual(send_mail.call_args.args[2], "user-sender@greenacres.info")
        resend_attempt = OperationalEmailAttempt.objects.filter(
            log_label="CrossCut sold-shed SMTP email",
            details__resend=True,
        ).get()
        self.assertEqual(resend_attempt.status, OperationalEmailAttempt.Status.SENT)
        self.assertEqual(resend_attempt.details["resend_of_attempt_id"], attempt.pk)
        self.assertEqual(resend_attempt.details["shed_id"], self.shed.pk)
        post.assert_called_once()
        args, kwargs = post.call_args
        self.assertEqual(args[0], "https://ntfy.example.test/crosscut_shed_notify")
        self.assertEqual(kwargs["headers"]["Title"], "NTFY-SHED-1 Monterey 10x16")
        body = kwargs["data"].decode("utf-8")
        self.assertIn("We've sold shed NTFY-SHED-1", body)

    @override_settings(
        CROSSCUT_DISCOVERY_ENV="production",
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    )
    def test_sold_shed_email_sends_without_gmail_compose(self):
        self._create_smtp_credential(
            self.user, sender_email="notify-user@greenacres.info"
        )

        response = self.client.post(
            reverse("sell_shed", args=[self.shed.pk]),
            {"customer_code": "ABC123"},
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertNotIn("compose_url", data)
        self.assertEqual(data["native_email"]["target"], SOLD_SHED_RECIPIENT)
        self.assertTrue(data["native_email"]["accepted"])

        self.assertEqual(len(mail.outbox), 1)
        sent = mail.outbox[0]
        self.assertEqual(sent.to, [SOLD_SHED_RECIPIENT])
        self.assertEqual(sent.from_email, "notify-user@greenacres.info")
        self.assertFalse(sent.subject.endswith(" DEV"))
        self.assertIn("We've sold shed NTFY-SHED-1", sent.body)
        self.assertEqual(len(sent.alternatives), 1)
        html_body, mimetype = sent.alternatives[0]
        self.assertEqual(mimetype, "text/html")
        self.assertNotIn("Sold Shed Notification", html_body)
        self.assertNotIn(
            "Please update the website and marketing workflow for this sold shed.",
            html_body,
        )
        self.assertNotIn(">Website Listing<", html_body)

        delivery = NotificationDelivery.objects.get(
            event_type=NotificationDelivery.EventType.SHED_SOLD,
            channel=NotificationDelivery.Channel.EMAIL,
        )
        self.assertEqual(delivery.status, NotificationDelivery.Status.SENT)
        self.assertEqual(delivery.target, SOLD_SHED_RECIPIENT)

    @override_settings(**NTFY_SETTINGS)
    @patch("inventory.services.operational_notifications.requests.post")
    def test_sold_shed_workflow_test_uses_sold_email_path_without_db_side_effects(
        self,
        post,
    ):
        post.return_value = successful_response()
        self._create_smtp_credential(
            self.user, sender_email="user-sender@greenacres.info"
        )
        connection = object()

        with (
            patch(
                "inventory.services.operational_email.get_connection",
                return_value=connection,
            ) as get_connection,
            patch(
                "inventory.services.operational_email.send_mail", return_value=1
            ) as send_mail,
        ):
            result = send_sold_shed_workflow_test_email(
                user=self.user,
                extra_targets=["monitor@greenacres.info", "Jacob@greenacres.info"],
            )

        self.assertTrue(result["accepted"])
        self.assertEqual(
            result["targets"], ["jacob@greenacres.info", "monitor@greenacres.info"]
        )
        self.assertEqual(result["sender_source"], "user")
        get_connection.assert_called_once_with(
            username="user-sender@greenacres.info",
            password="user app password",
            fail_silently=False,
        )
        send_mail.assert_called_once()
        self.assertEqual(send_mail.call_args.args[2], "user-sender@greenacres.info")
        self.assertEqual(
            send_mail.call_args.args[3],
            ["jacob@greenacres.info", "monitor@greenacres.info"],
        )
        self.assertTrue(send_mail.call_args.args[0].startswith("TEST EMAIL - "))
        self.assertIn("TEST-SOLD", send_mail.call_args.args[0])
        self.assertIn("TEST EMAIL - do not update", send_mail.call_args.args[1])
        self.assertIn("We've sold shed TEST-SOLD", send_mail.call_args.args[1])
        self.assertIn("Customer Code: TEST", send_mail.call_args.args[1])
        self.assertFalse(Shed.objects.filter(serial="TEST-SOLD").exists())
        self.assertFalse(
            NotificationDelivery.objects.filter(
                event_type=NotificationDelivery.EventType.SHED_SOLD,
                channel=NotificationDelivery.Channel.EMAIL,
            ).exists()
        )
        attempt = OperationalEmailAttempt.objects.get(
            log_label="CrossCut sold-shed SMTP workflow test email"
        )
        self.assertEqual(attempt.status, OperationalEmailAttempt.Status.SENT)
        self.assertEqual(
            attempt.recipient,
            "jacob@greenacres.info, monitor@greenacres.info",
        )
        post.assert_called_once()
        args, kwargs = post.call_args
        self.assertEqual(args[0], "https://ntfy.example.test/crosscut_shed_notify_test")
        self.assertEqual(kwargs["headers"]["Title"], "TEST - TEST-SOLD Monterey 10x16")
        body = kwargs["data"].decode("utf-8")
        self.assertTrue(body.startswith("TEST NOTIFICATION - "))
        self.assertIn("We've sold shed TEST-SOLD", body)


class LoadReceivedNotificationTests(TestCase):
    @override_settings(
        FEATURE_FLAGS={
            "ntfy_shed_sold_notifications": True,
            "ntfy_load_received_notifications": False,
        }
    )
    @patch("inventory.services.operational_notifications.requests.post")
    def test_load_received_is_skipped_until_event_type_is_enabled(self, post):
        load = TruckLoad.objects.create(
            year=2026,
            load_number=356,
            pickup_date=date.today(),
            received_date=date.today(),
        )

        notify_load_received(load)

        post.assert_not_called()
        delivery = NotificationDelivery.objects.get(
            event_type=NotificationDelivery.EventType.LOAD_RECEIVED,
            channel=NotificationDelivery.Channel.NTFY,
        )
        self.assertEqual(delivery.target, "crosscut_shed_notify")
        self.assertEqual(delivery.status, NotificationDelivery.Status.SKIPPED)
        self.assertEqual(
            delivery.error,
            "Feature flag ntfy_load_received_notifications is disabled.",
        )

    @override_settings(**NTFY_SETTINGS)
    @patch("inventory.services.operational_notifications.requests.post")
    def test_received_transition_uses_default_priority_once(self, post):
        post.return_value = successful_response()
        load = TruckLoad.objects.create(
            year=2026, load_number=357, pickup_date=date.today()
        )

        load.received_date = date.today()
        load.save(update_fields=["received_date"])
        load.notes = "routine update"
        load.save(update_fields=["notes"])

        post.assert_called_once()
        args, kwargs = post.call_args
        self.assertEqual(args[0], "https://ntfy.example.test/crosscut_shed_notify")
        self.assertEqual(kwargs["headers"]["Priority"], "default")
        self.assertEqual(
            NotificationDelivery.objects.filter(
                event_type=NotificationDelivery.EventType.LOAD_RECEIVED,
                channel=NotificationDelivery.Channel.NTFY,
                status=NotificationDelivery.Status.SENT,
            ).count(),
            1,
        )

    @override_settings(
        FEATURE_FLAGS={
            "ntfy_shed_sold_notifications": True,
            "ntfy_load_received_notifications": False,
        },
        NTFY_TOPIC="crosscut_shed_notify",
    )
    @patch("inventory.services.operational_notifications.requests.post")
    def test_disabled_channel_is_tracked_without_network_call(self, post):
        load = TruckLoad.objects.create(
            year=2026, load_number=358, pickup_date=date.today()
        )
        load.received_date = date.today()
        load.save(update_fields=["received_date"])

        post.assert_not_called()
        delivery = NotificationDelivery.objects.get(
            event_type=NotificationDelivery.EventType.LOAD_RECEIVED
        )
        self.assertEqual(delivery.status, NotificationDelivery.Status.SKIPPED)
        self.assertEqual(delivery.target, "crosscut_shed_notify")
        self.assertEqual(
            delivery.error,
            "Feature flag ntfy_load_received_notifications is disabled.",
        )


class NtfyTopicSeparationTests(TestCase):
    """TEST sends must never reach the production topic, and vice versa."""

    def test_test_topic_is_distinct_from_production_topic(self):
        self.assertNotEqual(settings.NTFY_TEST_TOPIC, settings.NTFY_TOPIC)

    @override_settings(
        FEATURE_FLAGS={"ntfy_shed_sold_notifications": True},
        NTFY_SERVER_URL="https://ntfy.example.test",
        NTFY_TOPIC="renamed_production_topic",
        NTFY_TEST_TOPIC="crosscut_shed_notify_test",
        NTFY_TOKEN="",
        NTFY_TIMEOUT_SECONDS=2,
    )
    @patch("inventory.services.operational_notifications.requests.post")
    def test_test_send_ignores_production_topic_renames(self, post):
        """NTFY_TEST_TOPIC is pinned, not derived from NTFY_TOPIC.

        Renaming the production topic used to rename the test topic with it,
        which would quietly publish TEST traffic to a channel nobody is
        subscribed to.
        """
        post.return_value = successful_response()

        call_command("send_ntfy_test")

        post.assert_called_once()
        url = post.call_args.args[0]
        self.assertEqual(url, "https://ntfy.example.test/crosscut_shed_notify_test")
        self.assertNotIn("renamed_production_topic", url)


class NtfySmokeTestCommandTests(TestCase):
    @override_settings(
        FEATURE_FLAGS={"ntfy_shed_sold_notifications": True},
        NTFY_TOKEN="",
        NTFY_TIMEOUT_SECONDS=2,
    )
    @patch("inventory.services.operational_notifications.requests.post")
    def test_send_ntfy_test_marks_title_and_body_as_test(self, post):
        post.return_value = successful_response()
        out = StringIO()

        call_command("send_ntfy_test", stdout=out)

        post.assert_called_once()
        args, kwargs = post.call_args
        self.assertEqual(
            args[0],
            "https://notify.jacob-mcgowin.us/crosscut_shed_notify_test",
        )
        self.assertEqual(kwargs["headers"]["Title"], "TEST - TEST-SOLD Monterey 10x16")
        body = kwargs["data"].decode("utf-8")
        self.assertTrue(body.startswith("TEST NOTIFICATION - "))
        self.assertIn("We've sold shed TEST-SOLD", body)
        self.assertIn("Customer Code: TEST", body)
        self.assertFalse(Shed.objects.filter(serial="TEST-SOLD").exists())
        self.assertIn("Sent ntfy test notification", out.getvalue())
        delivery = NotificationDelivery.objects.get(
            event_type=NotificationDelivery.EventType.SHED_SOLD,
            channel=NotificationDelivery.Channel.NTFY,
        )
        self.assertEqual(delivery.target, "crosscut_shed_notify_test")

    @override_settings(
        FEATURE_FLAGS={"ntfy_shed_sold_notifications": False},
        NTFY_TOPIC="crosscut_shed_notify",
    )
    @patch("inventory.services.operational_notifications.requests.post")
    def test_send_ntfy_test_fails_when_ntfy_is_disabled(self, post):
        with self.assertRaises(CommandError) as context:
            call_command("send_ntfy_test")

        post.assert_not_called()
        self.assertIn("ntfy test notification was skipped", str(context.exception))
        delivery = NotificationDelivery.objects.get(
            event_type=NotificationDelivery.EventType.SHED_SOLD,
            channel=NotificationDelivery.Channel.NTFY,
        )
        self.assertEqual(delivery.status, NotificationDelivery.Status.SKIPPED)
        self.assertEqual(
            delivery.error,
            "Feature flag ntfy_shed_sold_notifications is disabled.",
        )

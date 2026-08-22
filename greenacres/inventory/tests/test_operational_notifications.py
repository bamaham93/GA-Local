from datetime import date
import smtplib
from unittest.mock import Mock, patch

from cryptography.fernet import Fernet
from django.contrib.auth.models import User
from django.contrib.messages import get_messages
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import UserEmailCredential
from inventory.models import (
    NotificationDelivery,
    Shed,
    SoldShedEmailRecipient,
    TruckLoad,
)
from inventory.services.operational_notifications import (
    send_sold_shed_workflow_test_email,
)


CREDENTIAL_TEST_KEY = Fernet.generate_key().decode("utf-8")
SOLD_SHED_RECIPIENT = "Jacob@greenacres.info"

NTFY_SETTINGS = {
    "NTFY_ENABLED": True,
    "NTFY_SERVER_URL": "https://ntfy.example.test",
    "NTFY_TOPIC": "crosscut_shed_notify",
    "NTFY_TOKEN": "test-token",
    "NTFY_TIMEOUT_SECONDS": 2,
}


def successful_response():
    response = Mock()
    response.raise_for_status.return_value = None
    return response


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
        SoldShedEmailRecipient.objects.update_or_create(
            email=SOLD_SHED_RECIPIENT,
            defaults={"name": "Jacob"},
        )

    @override_settings(**NTFY_SETTINGS)
    @patch("inventory.services.operational_notifications.requests.post")
    def test_sold_transition_uses_low_priority_and_no_sensitive_details(self, post):
        post.return_value = successful_response()
        self.shed.customer_code = "SECRET-CUSTOMER"
        self.shed.status = Shed.Status.SOLD
        self.shed.save()

        post.assert_called_once()
        args, kwargs = post.call_args
        self.assertEqual(args[0], "https://ntfy.example.test/crosscut_shed_notify")
        self.assertEqual(kwargs["headers"]["Priority"], "low")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer test-token")
        self.assertNotIn(b"SECRET-CUSTOMER", kwargs["data"])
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
        **NTFY_SETTINGS,
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    )
    @patch("inventory.services.operational_notifications.requests.post")
    def test_ntfy_failure_does_not_block_sale_or_email_channel(self, post):
        post.side_effect = RuntimeError("ntfy unavailable")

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
        DEFAULT_FROM_EMAIL="sender@greenacres.info",
    )
    def test_sold_shed_native_email_sends_to_admin_recipients(self):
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
        self.assertEqual(sent.from_email, "sender@greenacres.info")
        self.assertEqual(sent.to, [SOLD_SHED_RECIPIENT])
        self.assertTrue(sent.subject.endswith(" DEV"))
        self.assertIn("We've sold shed NTFY-SHED-1", sent.body)
        self.assertEqual(len(sent.alternatives), 1)
        html_body, mimetype = sent.alternatives[0]
        self.assertEqual(mimetype, "text/html")
        self.assertIn("Sold Shed Notification", html_body)
        self.assertIn("We've sold shed NTFY-SHED-1", html_body)

        delivery = NotificationDelivery.objects.get(
            event_type=NotificationDelivery.EventType.SHED_SOLD,
            channel=NotificationDelivery.Channel.EMAIL,
        )
        self.assertEqual(delivery.status, NotificationDelivery.Status.SENT)
        self.assertEqual(delivery.target, SOLD_SHED_RECIPIENT)

    @override_settings(
        CROSSCUT_CREDENTIAL_ENCRYPTION_KEY=CREDENTIAL_TEST_KEY,
        DEFAULT_FROM_EMAIL="settings-sender@greenacres.info",
    )
    def test_sold_shed_native_email_uses_actor_smtp_credential(self):
        credential = UserEmailCredential(
            user=self.user,
            sender_email="user-sender@greenacres.info",
            is_enabled=True,
        )
        credential.set_app_password("user app password")
        credential.save()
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
        self.assertEqual(send_mail.call_args.args[3], [SOLD_SHED_RECIPIENT])
        self.assertIs(send_mail.call_args.kwargs["connection"], connection)

        delivery = NotificationDelivery.objects.get(
            event_type=NotificationDelivery.EventType.SHED_SOLD,
            channel=NotificationDelivery.Channel.EMAIL,
        )
        self.assertEqual(delivery.status, NotificationDelivery.Status.SENT)
        self.assertEqual(delivery.target, SOLD_SHED_RECIPIENT)

    @override_settings(
        CROSSCUT_CREDENTIAL_ENCRYPTION_KEY=CREDENTIAL_TEST_KEY,
        DEFAULT_FROM_EMAIL="settings-sender@greenacres.info",
    )
    def test_sold_shed_native_email_uses_settings_when_actor_credential_disabled(self):
        credential = UserEmailCredential(
            user=self.user,
            sender_email="user-sender@greenacres.info",
            is_enabled=False,
        )
        credential.set_app_password("user app password")
        credential.save()

        with patch(
            "inventory.services.operational_email.send_mail", return_value=1
        ) as send_mail:
            response = self.client.post(
                reverse("sell_shed", args=[self.shed.pk]),
                {"customer_code": "ABC123"},
            )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["native_email"]["sender_source"], "settings")
        self.assertTrue(data["native_email"]["accepted"])
        send_mail.assert_called_once()
        self.assertEqual(
            send_mail.call_args.args[2], "settings-sender@greenacres.info"
        )

    @override_settings(DEFAULT_FROM_EMAIL="sender@greenacres.info")
    @patch(
        "inventory.services.operational_email.send_mail",
        side_effect=smtplib.SMTPAuthenticationError(535, b"5.7.8 Bad credentials"),
    )
    def test_sold_shed_native_failure_warns_and_does_not_block_sale(self, send_mail):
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
        messages = [str(message) for message in get_messages(response.wsgi_request)]
        self.assertTrue(
            any(
                "Shed was marked sold, but the native SMTP email failed" in message
                for message in messages
            )
        )

    @override_settings(
        CROSSCUT_DISCOVERY_ENV="production",
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        DEFAULT_FROM_EMAIL="sender@greenacres.info",
    )
    def test_sold_shed_email_sends_without_gmail_compose(self):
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
        self.assertEqual(sent.from_email, "sender@greenacres.info")
        self.assertFalse(sent.subject.endswith(" DEV"))
        self.assertIn("We've sold shed NTFY-SHED-1", sent.body)
        self.assertEqual(len(sent.alternatives), 1)
        html_body, mimetype = sent.alternatives[0]
        self.assertEqual(mimetype, "text/html")
        self.assertIn("Sold Shed Notification", html_body)

        delivery = NotificationDelivery.objects.get(
            event_type=NotificationDelivery.EventType.SHED_SOLD,
            channel=NotificationDelivery.Channel.EMAIL,
        )
        self.assertEqual(delivery.status, NotificationDelivery.Status.SENT)
        self.assertEqual(delivery.target, SOLD_SHED_RECIPIENT)

    @override_settings(
        CROSSCUT_CREDENTIAL_ENCRYPTION_KEY=CREDENTIAL_TEST_KEY,
        DEFAULT_FROM_EMAIL="settings-sender@greenacres.info",
    )
    def test_sold_shed_workflow_test_uses_sold_email_path_without_db_side_effects(self):
        credential = UserEmailCredential(
            user=self.user,
            sender_email="user-sender@greenacres.info",
            is_enabled=True,
        )
        credential.set_app_password("user app password")
        credential.save()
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
        self.assertEqual(get_connection.call_count, 2)
        self.assertEqual(send_mail.call_count, 2)
        self.assertEqual(send_mail.call_args_list[0].args[2], "user-sender@greenacres.info")
        self.assertEqual(send_mail.call_args_list[0].args[3], ["jacob@greenacres.info"])
        self.assertIn("TEST-SOLD", send_mail.call_args_list[0].args[0])
        self.assertIn("TEST EMAIL - do not update", send_mail.call_args_list[0].args[1])
        self.assertIn("We've sold shed TEST-SOLD", send_mail.call_args_list[0].args[1])
        self.assertIn("Customer Code: TEST", send_mail.call_args_list[0].args[1])
        self.assertFalse(Shed.objects.filter(serial="TEST-SOLD").exists())
        self.assertFalse(
            NotificationDelivery.objects.filter(
                event_type=NotificationDelivery.EventType.SHED_SOLD,
                channel=NotificationDelivery.Channel.EMAIL,
            ).exists()
        )


class LoadReceivedNotificationTests(TestCase):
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

    @override_settings(NTFY_ENABLED=False, NTFY_TOPIC="crosscut_shed_notify")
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

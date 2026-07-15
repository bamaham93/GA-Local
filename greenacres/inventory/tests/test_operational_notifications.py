from datetime import date
from unittest.mock import Mock, patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from inventory.models import NotificationDelivery, Shed, TruckLoad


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

    @override_settings(**NTFY_SETTINGS)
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
            NotificationDelivery.Status.PREPARED,
        )
        self.assertIn("compose_url", response.json())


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

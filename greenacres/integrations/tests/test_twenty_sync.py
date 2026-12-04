import json
from datetime import date, timedelta
from io import StringIO
from unittest.mock import Mock, patch

import requests
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from integrations.models import TwentySyncEvent
from inventory.models import ExtraLoadItem, ShadeStructure, Shed, TruckLoad


def create_shed(**overrides):
    fields = {
        "serial": "LS123456",
        "width": "10",
        "length": "16",
        "style": Shed.Style.MONTEREY,
        "siding_painted": True,
        "siding_color": Shed.Color.WHITE,
        "trim_color": Shed.Color.BLACK,
        "roofing_color": Shed.RoofingColor.DUAL_BLACK,
        "status": Shed.Status.INVENTORY,
    }
    fields.update(overrides)
    return Shed.objects.create(**fields)


@override_settings(TWENTY_SYNC_ENABLED=True)
class TwentySyncQueueTests(TestCase):
    def test_create_events_are_queued_for_tracked_models(self):
        with self.captureOnCommitCallbacks(execute=True):
            load = TruckLoad.objects.create(
                year=2026,
                load_number=7,
                pickup_date=date(2026, 8, 3),
            )
            create_shed(serial="LS260001", load=load)
            ShadeStructure.objects.create(
                serial="CL264001",
                width="12",
                length="16",
                structure_style=ShadeStructure.StructureStyle.PAVILION,
                shape=ShadeStructure.Shape.RECTANGLE,
                load=load,
            )
            ExtraLoadItem.objects.create(
                name="Patio Chairs",
                category=ExtraLoadItem.Category.FURNITURE,
                serial="ELI-1",
                load=load,
            )

        events = {
            event.source_model: event
            for event in TwentySyncEvent.objects.order_by("source_model")
        }
        self.assertEqual(
            set(events),
            {
                "inventory.TruckLoad",
                "inventory.Shed",
                "inventory.ShadeStructure",
                "inventory.ExtraLoadItem",
            },
        )
        self.assertTrue(
            all(event.action == TwentySyncEvent.Action.CREATED for event in events.values())
        )
        self.assertEqual(events["inventory.Shed"].payload["data"]["serial"], "LS260001")
        self.assertEqual(
            events["inventory.TruckLoad"].payload["data"]["loadNumber"],
            7,
        )

    def test_update_and_delete_events_capture_actions(self):
        shed = create_shed()

        with self.captureOnCommitCallbacks(execute=True):
            shed.notes = "Moved to front row"
            shed.save(update_fields=["notes"])

        with self.captureOnCommitCallbacks(execute=True):
            shed.delete()

        actions = list(TwentySyncEvent.objects.values_list("action", flat=True))
        self.assertEqual(
            actions,
            [
                TwentySyncEvent.Action.UPDATED,
                TwentySyncEvent.Action.DELETED,
            ],
        )

    def test_extra_load_item_containment_change_queues_update(self):
        shed = create_shed(serial="LS260002")
        item = ExtraLoadItem.objects.create(name="Loose Hardware")

        with self.captureOnCommitCallbacks(execute=True):
            item.contained_in_sheds.add(shed)

        event = TwentySyncEvent.objects.get()
        self.assertEqual(event.action, TwentySyncEvent.Action.UPDATED)
        self.assertEqual(event.source_model, "inventory.ExtraLoadItem")
        contained_ids = event.payload["data"]["containedInShedIds"]
        contained_labels = event.payload["data"]["containedInShedLabels"]
        self.assertIsInstance(contained_ids, str)
        self.assertIsInstance(contained_labels, str)
        self.assertEqual(json.loads(contained_ids), [str(shed.pk)])
        self.assertEqual(json.loads(contained_labels), [str(shed)])

    @override_settings(TWENTY_SYNC_ENABLED=False)
    def test_disabled_sync_does_not_queue_events(self):
        with self.captureOnCommitCallbacks(execute=True):
            TruckLoad.objects.create(year=2026, load_number=12)

        self.assertEqual(TwentySyncEvent.objects.count(), 0)

    def test_backfill_queues_only_records_without_prior_events(self):
        load = TruckLoad.objects.create(year=2026, load_number=15)
        shed = create_shed(serial="LS260015", load=load)
        TwentySyncEvent.objects.all().delete()
        TwentySyncEvent.objects.create(
            source_content_type=ContentType.objects.get_for_model(load),
            source_model=load._meta.label,
            source_object_id=str(load.pk),
            source_label=str(load),
            action=TwentySyncEvent.Action.CREATED,
            payload={"externalId": f"crosscut:{load._meta.label}:{load.pk}"},
        )

        out = StringIO()
        call_command("backfill_twenty_sync", stdout=out)

        events = TwentySyncEvent.objects.order_by("source_model")
        self.assertEqual(events.count(), 2)
        shed_event = events.get(source_model=shed._meta.label)
        self.assertEqual(shed_event.source_object_id, str(shed.pk))
        self.assertEqual(shed_event.action, TwentySyncEvent.Action.CREATED)
        self.assertIn("1 queued, 1 skipped", out.getvalue())

    def test_backfill_dry_run_does_not_create_events(self):
        TruckLoad.objects.create(year=2026, load_number=16)
        TwentySyncEvent.objects.all().delete()
        out = StringIO()

        call_command("backfill_twenty_sync", "--dry-run", stdout=out)

        self.assertEqual(TwentySyncEvent.objects.count(), 0)
        self.assertIn("1 would queue, 0 skipped", out.getvalue())

    def test_backfill_can_force_one_model(self):
        load = TruckLoad.objects.create(year=2026, load_number=17)
        item = ExtraLoadItem.objects.create(name="Patio Chairs", load=load)
        TwentySyncEvent.objects.all().delete()
        out = StringIO()

        call_command(
            "backfill_twenty_sync",
            "--model",
            "extraLoadItem",
            "--force",
            stdout=out,
        )

        event = TwentySyncEvent.objects.get()
        self.assertEqual(event.source_model, item._meta.label)
        self.assertEqual(event.source_object_id, str(item.pk))
        self.assertEqual(event.payload["data"]["containedInShedIds"], "[]")
        self.assertEqual(event.payload["data"]["containedInShedLabels"], "[]")
        self.assertIn("1 queued, 0 skipped", out.getvalue())


@override_settings(
    TWENTY_SYNC_WEBHOOK_URL="http://twenty.local/webhooks/workflow/test",
    TWENTY_SYNC_TIMEOUT_SECONDS=2,
    TWENTY_SYNC_RETRY_BASE_SECONDS=60,
    TWENTY_SYNC_MAX_RETRY_DELAY_SECONDS=3600,
)
class TwentySyncDeliveryTests(TestCase):
    def create_event(self):
        event = TwentySyncEvent.objects.create(
            source_content_type=ContentType.objects.get_for_model(TruckLoad),
            source_model="inventory.TruckLoad",
            source_object_id="99",
            source_label="2026 Load #99",
            action=TwentySyncEvent.Action.CREATED,
            payload={
                "eventId": "test-event",
                "source": "crosscut",
                "action": "created",
            },
        )
        return event

    @patch("integrations.services.twenty.requests.post")
    def test_command_posts_due_event_and_marks_sent(self, mock_post):
        response = Mock()
        response.raise_for_status.return_value = None
        mock_post.return_value = response
        event = self.create_event()
        out = StringIO()

        call_command("sync_twenty", stdout=out)

        event.refresh_from_db()
        self.assertEqual(event.status, TwentySyncEvent.Status.SENT)
        self.assertIsNotNone(event.sent_at)
        mock_post.assert_called_once()
        self.assertEqual(
            mock_post.call_args.kwargs["headers"]["X-CrossCut-Event-Id"],
            str(event.event_id),
        )
        self.assertIn("1 sent, 0 failed, 0 skipped", out.getvalue())

    @patch("integrations.services.twenty.requests.post")
    def test_command_marks_failed_event_for_retry_when_twenty_is_offline(
        self, mock_post
    ):
        mock_post.side_effect = requests.RequestException("offline")
        event = self.create_event()

        call_command("sync_twenty", stdout=StringIO())

        event.refresh_from_db()
        self.assertEqual(event.status, TwentySyncEvent.Status.FAILED)
        self.assertEqual(event.attempts, 1)
        self.assertIn("offline", event.last_error)
        self.assertIsNotNone(event.next_attempt_at)

    @patch("integrations.services.twenty.requests.post")
    def test_command_stops_after_first_failure_to_preserve_event_order(
        self, mock_post
    ):
        mock_post.side_effect = requests.RequestException("offline")
        first_event = self.create_event()
        second_event = self.create_event()

        call_command("sync_twenty", stdout=StringIO())

        first_event.refresh_from_db()
        second_event.refresh_from_db()
        self.assertEqual(first_event.status, TwentySyncEvent.Status.FAILED)
        self.assertEqual(second_event.status, TwentySyncEvent.Status.PENDING)
        mock_post.assert_called_once()

    @override_settings(TWENTY_SYNC_WEBHOOK_URL="")
    def test_dry_run_does_not_require_webhook_url(self):
        self.create_event()
        out = StringIO()

        call_command("sync_twenty", "--dry-run", stdout=out)

        self.assertIn("0 sent, 0 failed, 1 skipped", out.getvalue())


@override_settings(
    TWENTY_SYNC_WEBHOOK_URL="http://twenty.local/webhooks/workflow/test",
    TWENTY_SYNC_TIMEOUT_SECONDS=2,
    TWENTY_SYNC_RETRY_BASE_SECONDS=60,
    TWENTY_SYNC_MAX_RETRY_DELAY_SECONDS=3600,
)
class TwentySyncAdminTests(TestCase):
    def setUp(self):
        self.admin_user = get_user_model().objects.create_superuser(
            username="admin",
            email="admin@example.com",
            password="password",
        )
        self.client.force_login(self.admin_user)

    def create_failed_event(self, source_object_id="99"):
        return TwentySyncEvent.objects.create(
            source_content_type=ContentType.objects.get_for_model(TruckLoad),
            source_model="inventory.TruckLoad",
            source_object_id=source_object_id,
            source_label=f"2026 Load #{source_object_id}",
            action=TwentySyncEvent.Action.CREATED,
            payload={
                "eventId": f"test-event-{source_object_id}",
                "source": "crosscut",
                "action": "created",
            },
            status=TwentySyncEvent.Status.FAILED,
            attempts=1,
            last_error="timed out",
            last_attempt_at=timezone.now(),
            next_attempt_at=timezone.now() + timedelta(hours=1),
        )

    def test_changelist_shows_retry_failed_button(self):
        url = reverse("admin:integrations_twentysyncevent_changelist")

        response = self.client.get(url)

        self.assertContains(response, "Retry failed events")
        self.assertContains(
            response,
            reverse("admin:integrations_twentysyncevent_retry_failed"),
        )

    @patch("integrations.services.twenty.requests.post")
    def test_retry_failed_button_requires_post(self, mock_post):
        event = self.create_failed_event("99")
        url = reverse("admin:integrations_twentysyncevent_retry_failed")

        response = self.client.get(url)

        self.assertEqual(response.status_code, 405)
        event.refresh_from_db()
        self.assertEqual(event.status, TwentySyncEvent.Status.FAILED)
        mock_post.assert_not_called()

    @patch("integrations.services.twenty.requests.post")
    def test_retry_failed_button_makes_failed_events_due_and_runs_worker(
        self, mock_post
    ):
        response = Mock()
        response.raise_for_status.return_value = None
        mock_post.return_value = response
        first_event = self.create_failed_event("99")
        second_event = self.create_failed_event("100")
        url = reverse("admin:integrations_twentysyncevent_retry_failed")

        response = self.client.post(url, follow=True)

        self.assertRedirects(
            response,
            reverse("admin:integrations_twentysyncevent_changelist"),
        )
        first_event.refresh_from_db()
        second_event.refresh_from_db()
        self.assertEqual(first_event.status, TwentySyncEvent.Status.SENT)
        self.assertEqual(second_event.status, TwentySyncEvent.Status.SENT)
        self.assertEqual(mock_post.call_count, 2)
        self.assertContains(
            response,
            "Made 2 failed Twenty sync event(s) due and ran the sync worker: "
            "2 sent, 0 failed, 0 skipped.",
        )

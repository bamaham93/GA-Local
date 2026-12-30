"""Loading Briefs sent near pickup: reminders, automatic sending and changes."""

import base64
from datetime import date, timedelta
from io import BytesIO
from unittest.mock import patch

from accounts.models import UserEmailCredential
from cryptography.fernet import Fernet
from delivery.models import LoadingBriefSettings
from delivery.services.loading_brief import (
    due_briefs,
    due_date,
    plan_state,
    saved_pictures,
)
from delivery.tasks import loading_briefs_due
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core import mail
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from inventory.models import NotificationDelivery, Shed, TruckLoad, TruckLoadDriver
from notifications.models import EmailTemplate, Notification, Person
from PIL import Image


class DueDate(SimpleTestCase):
    def test_a_weekend_moves_back_to_friday(self):
        self.assertEqual(due_date(date(2027, 1, 7), 2), date(2027, 1, 5))  # Tuesday
        self.assertEqual(due_date(date(2027, 1, 11), 2), date(2027, 1, 8))  # Monday
        self.assertEqual(due_date(date(2027, 1, 12), 2), date(2027, 1, 8))


@override_settings(CROSSCUT_CREDENTIAL_ENCRYPTION_KEY=Fernet.generate_key().decode())
class LoadingBriefs(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("planner", is_staff=True)
        credential = UserEmailCredential(
            user=self.user, sender_email="planner@example.test", is_enabled=True
        )
        credential.set_app_password("app password")
        credential.save()
        self.client.force_login(self.user)
        self.driver = TruckLoadDriver.objects.create(display_name="Sam")
        self.person = Person.objects.create(
            name="Sam", email="sam@example.test", driver=self.driver
        )
        self.load = TruckLoad.objects.create(
            year=2027,
            load_number=3,
            ordered=True,
            driver=self.driver,
            pickup_date=timezone.localdate() + timedelta(days=1),
        )
        self.shed = Shed.objects.create(
            serial="LS3", width="10", length="12", style="AFram", load=self.load
        )
        EmailTemplate.objects.filter(event_type="loading_brief").update(enabled=True)
        self.url = reverse("loading_brief", args=[self.load.pk])

    def automatic(self):
        LoadingBriefSettings(mode="auto").save()
        sender = patch(
            "accounts.services.global_smtp_credential",
            return_value=UserEmailCredential.objects.get(),
        )
        sender.start()
        self.addCleanup(sender.stop)

    def send(self, **extra):
        page = self.client.get(self.url)
        data = {"seen": page.context["seen"], "after": page.context["latest"], **extra}
        return self.client.post(self.url, data, follow=True)

    def test_reminding_is_the_default_and_sends_nothing(self):
        loading_briefs_due()
        loading_briefs_due()
        self.assertEqual(mail.outbox, [])
        notice = Notification.objects.get(category="loading_brief_due")
        self.assertIn("Send the Loading Brief to Sam", notice.message)
        api = self.client.get(reverse("notifications:get_notifications")).json()
        self.assertEqual(api["notifications"][0]["action_url"], self.url)
        self.assertContains(
            self.client.get(reverse("load_planning_dashboard")), "Loading Briefs due"
        )

    def test_a_dismissed_reminder_stays_dismissed_until_it_changes(self):
        loading_briefs_due()
        Notification.objects.get().dismiss()
        loading_briefs_due()
        self.assertFalse(Notification.objects.filter(dismissed=False).exists())
        self.load.driver = None
        self.load.save()
        loading_briefs_due()
        self.assertIn("no driver", Notification.objects.get(dismissed=False).message)

    def test_sending_by_hand_clears_the_reminder(self):
        loading_briefs_due()
        self.assertContains(self.send(), "Sent to sam@example.test")
        (message,) = mail.outbox
        self.assertEqual(message.attachments[0][0], "Load 2027-3 Loading Brief.pdf")
        self.assertEqual(due_briefs(), [])
        loading_briefs_due()
        self.assertFalse(Notification.objects.filter(dismissed=False).exists())
        self.assertContains(self.send(), "Confirm that you want to send it again")
        self.assertEqual(len(mail.outbox), 1)
        self.send(again="yes")
        self.assertEqual(len(mail.outbox), 2)

    def test_two_tabs_send_once(self):
        page = self.client.get(self.url)
        data = {"seen": page.context["seen"], "after": 0, "again": "yes"}
        self.client.post(self.url, data)
        self.client.post(self.url, data)
        self.assertEqual(len(mail.outbox), 1)

    def test_automatic_sends_each_load_once(self):
        self.automatic()
        loading_briefs_due()
        loading_briefs_due()
        self.assertEqual([m.to for m in mail.outbox], [["sam@example.test"]])
        self.assertTrue(self.load.brief_sends.get().automatic)
        self.assertFalse(Notification.objects.exists())

    def test_automatic_never_sends_a_changed_plan_by_itself(self):
        self.automatic()
        loading_briefs_due()
        Shed.objects.create(
            serial="LS4", width="10", length="16", style="AFram", load=self.load
        )
        loading_briefs_due()
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("plan changed", Notification.objects.get().message)
        self.assertContains(self.client.get(self.url), "plan changed since they got it")

    def test_automatic_leaves_out_loads_that_are_not_ready(self):
        self.automatic()
        self.person.email = ""
        self.person.save()
        loading_briefs_due()
        self.assertIn("no working email", Notification.objects.get().message)
        TruckLoad.objects.update(ordered=False)
        self.assertEqual(due_briefs(), [])
        TruckLoad.objects.update(ordered=True, pickup_date=date(2099, 1, 5))
        self.assertEqual(due_briefs(), [])
        self.assertEqual(mail.outbox, [])

    def test_a_failure_is_reported_and_leaves_a_reminder(self):
        self.automatic()
        EmailTemplate.objects.update(enabled=False)
        with self.assertRaisesRegex(RuntimeError, "Load 2027-3"):
            loading_briefs_due()
        self.assertTrue(Notification.objects.exists())

    def test_an_unknown_outcome_is_not_sent_again_automatically(self):
        import smtplib

        self.automatic()
        with patch(
            "django.core.mail.backends.locmem.EmailBackend.send_messages",
            side_effect=smtplib.SMTPServerDisconnected("gone"),
        ):
            with self.assertRaises(RuntimeError):
                loading_briefs_due()
        self.assertEqual(NotificationDelivery.objects.get().status, "uncertain")
        loading_briefs_due()
        self.assertEqual(mail.outbox, [])

    def test_drawn_sheds_are_kept_for_this_plan_only(self):
        picture = BytesIO()
        Image.new("RGB", (40, 20), "green").save(picture, "JPEG")
        value = (
            "data:image/jpeg;base64," + base64.b64encode(picture.getvalue()).decode()
        )
        key = plan_state(self.load)[1]
        url = reverse("save_brief_pictures", args=[self.load.pk])
        data = {"key": key, "guide": value, "side": value, "top": value}
        self.assertEqual(self.client.post(url, data | {"key": "old"}).status_code, 409)
        self.assertEqual(self.client.post(url, data | {"top": "x"}).status_code, 422)
        self.assertTrue(self.client.post(url, data).json()["saved"])
        self.assertEqual(set(saved_pictures(self.load, key)), {"guide", "side", "top"})
        self.assertFalse(self.client.get(self.url).context["draw_pictures"])
        self.shed.length = "16"
        self.shed.save()
        self.assertTrue(self.client.get(self.url).context["draw_pictures"])

    def test_the_mode_is_changed_in_crosscut_by_management(self):
        url = reverse("notifications:brief_settings")
        self.assertEqual(self.client.get(url).status_code, 403)
        self.user.groups.add(Group.objects.get_or_create(name="Management")[0])
        self.client.post(url, {"mode": "auto", "days_before": 1})
        current = LoadingBriefSettings.current()
        self.assertEqual((current.mode, current.days_before), ("auto", 1))
        self.assertEqual(current.updated_by, self.user)
        self.client.post(url, {"mode": "auto", "days_before": 99})
        self.assertEqual(LoadingBriefSettings.current().days_before, 1)

    def test_other_people_cannot_send(self):
        self.client.force_login(get_user_model().objects.create_user("seller"))
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url).status_code, 403)

    def test_automatic_needs_the_pdf_to_reach_the_driver(self):
        self.automatic()
        email = EmailTemplate.objects.get(event_type="loading_brief")
        email.sections.filter(part="loading_brief").delete()
        for _ in range(2):
            with self.assertRaisesRegex(RuntimeError, "does not reach the driver"):
                loading_briefs_due()
        self.assertEqual(mail.outbox, [])

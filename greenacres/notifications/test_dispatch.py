"""Shared notification dispatcher (issue #590). No test sends real mail."""

import importlib
import smtplib
from unittest.mock import patch

from accounts.models import UserEmailCredential
from cryptography.fernet import Fernet
from django.apps import apps
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from inventory.models import (
    NotificationDelivery,
    OperationalEmailAttempt,
    Shed,
    SoldShedEmailRecipient,
)
from inventory.services.operational_notifications import (
    resend_sold_shed_email_from_attempt,
    send_sold_shed_native_email,
)
from notifications import events
from notifications.dispatch import dispatch_event
from notifications.models import (
    NotificationRule,
    RecipientList,
    RecipientListMember,
)

SEND = "inventory.services.operational_email.send_mail"
Status = NotificationDelivery.Status


@override_settings(CROSSCUT_CREDENTIAL_ENCRYPTION_KEY=Fernet.generate_key().decode())
class DispatchBase(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("sender", password="x")
        credential = UserEmailCredential(
            user=self.user, sender_email="sender@example.test", is_enabled=True
        )
        credential.set_app_password("app password")
        credential.save()

    def make_rule(self, slug, event_type, template, *emails, enabled=True):
        recipient_list = RecipientList.objects.create(name=slug, slug=slug)
        for email in emails:
            RecipientListMember.objects.create(
                recipient_list=recipient_list, email=email
            )
        return NotificationRule.objects.create(
            name=slug,
            slug=slug,
            event_type=event_type,
            template_key=template,
            recipient_list=recipient_list,
            enabled=enabled,
        )


class ShadeEventTests(DispatchBase):
    """A second kind of event needs no shed code."""

    def setUp(self):
        super().setUp()

        def render(audience):
            return lambda event: events.RenderedMessage(
                subject=f"{audience}: {event.data['name']}", body=event.data[audience]
            )

        definition = events.EventDefinition(
            key="shade_ready",
            label="Shade structure ready",
            description="Test only",
            log_label="Shade test",
            noun="shade",
            templates={
                f"shade.{name}": events.MessageTemplate(
                    key=f"shade.{name}", label=name, audience=name, render=render(name)
                )
                for name in ("sales", "operations")
            },
        )
        patcher = patch.dict(events._REGISTRY, {"shade_ready": definition})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.event = events.Event(
            type="shade_ready",
            key="shade_ready:7",
            actor=self.user,
            data={"name": "Pergola", "sales": "for sale", "operations": "bay 4"},
        )

    def test_each_rule_reaches_only_its_audience_with_its_own_content(self):
        self.make_rule("s", "shade_ready", "shade.sales", "sales@example.test")
        self.make_rule("o", "shade_ready", "shade.operations", "ops@example.test")
        self.make_rule(
            "off", "shade_ready", "shade.sales", "nobody@example.test", enabled=False
        )

        results = dispatch_event(self.event)

        self.assertEqual({r.status for r in results}, {"sent"})
        sent = {tuple(m.to): m.body for m in mail.outbox}
        self.assertEqual(
            sent,
            {("sales@example.test",): "for sale", ("ops@example.test",): "bay 4"},
        )

    def test_repeating_an_occurrence_does_not_send_again(self):
        self.make_rule("s", "shade_ready", "shade.sales", "sales@example.test")
        dispatch_event(self.event)
        again = dispatch_event(self.event)
        self.assertEqual(len(mail.outbox), 1)
        self.assertTrue(again[0].duplicate)
        self.assertFalse(again[0].accepted)

    def test_claimed_or_unknown_delivery_is_never_retried_automatically(self):
        self.make_rule("s", "shade_ready", "shade.sales", "sales@example.test")
        for status in (Status.SENDING, Status.UNCERTAIN, Status.FAILED):
            NotificationDelivery.objects.all().delete()
            NotificationDelivery.objects.create(
                event_key=self.event.key,
                event_type="shade_ready",
                channel="email",
                rule_key="s",
                status=status,
            )
            self.assertTrue(dispatch_event(self.event)[0].duplicate)
        self.assertEqual(mail.outbox, [])

    def test_failing_template_does_not_stop_the_other_rule(self):
        self.make_rule("bad", "shade_ready", "missing", "a@example.test")
        self.make_rule("good", "shade_ready", "shade.sales", "b@example.test")
        statuses = {r.rule_key: r.status for r in dispatch_event(self.event)}
        self.assertEqual(statuses, {"bad": "failed", "good": "sent"})

    def test_paused_address_is_skipped_and_history_keeps_resolved_addresses(self):
        rule = self.make_rule(
            "s", "shade_ready", "shade.sales", "a@example.test", "b@example.test"
        )
        rule.recipient_list.members.filter(email="b@example.test").update(active=False)
        dispatch_event(self.event)
        rule.recipient_list.members.all().delete()
        delivery = NotificationDelivery.objects.get()
        self.assertEqual(delivery.recipients, ["a@example.test"])
        self.assertEqual(delivery.actor, self.user)

    def test_dropped_connection_is_recorded_as_unknown_not_failed(self):
        self.make_rule("s", "shade_ready", "shade.sales", "a@example.test")
        for error, expected in (
            (smtplib.SMTPServerDisconnected("gone"), Status.UNCERTAIN),
            (TimeoutError("slow"), Status.UNCERTAIN),
            (ConnectionRefusedError("closed"), Status.FAILED),
            (smtplib.SMTPAuthenticationError(535, b"no"), Status.FAILED),
        ):
            NotificationDelivery.objects.all().delete()
            with patch(SEND, side_effect=error):
                result = dispatch_event(self.event)[0]
            self.assertEqual(result.status, expected, error)
            self.assertEqual(NotificationDelivery.objects.get().status, expected)


class RuleConfigurationTests(DispatchBase):
    def test_same_address_in_another_case_is_rejected(self):
        rule = self.make_rule("s", "shed_sold", "shed_sold.internal", "A@example.test")
        with self.assertRaises(IntegrityError), transaction.atomic():
            RecipientListMember.objects.create(
                recipient_list=rule.recipient_list, email=" a@EXAMPLE.test "
            )

    def test_rule_rejects_a_template_from_another_event(self):
        rule = self.make_rule("s", "shed_sold", "load.other", "a@example.test")
        with self.assertRaises(ValidationError) as caught:
            rule.full_clean()
        self.assertIn("template_key", caught.exception.message_dict)

    def test_new_rules_start_off(self):
        self.assertFalse(NotificationRule().enabled)

    def test_optional_addresses_leave_out_people_who_always_get_it(self):
        rule = self.make_rule("s", "shed_sold", "shed_sold.internal", "a@example.test")
        optional = RecipientList.objects.create(name="opt", slug="opt")
        for email in ("A@example.test", "c@example.test"):
            RecipientListMember.objects.create(recipient_list=optional, email=email)
        rule.optional_recipient_list = optional
        self.assertEqual(rule.optional_recipients(), ["c@example.test"])


class SoldShedCutoverTests(DispatchBase):
    def setUp(self):
        super().setUp()
        self.shed = Shed.objects.create(
            serial="CUT-1", width="10", length="16", style="AFram", status="inv"
        )

    def test_migration_copies_every_address_once(self):
        RecipientList.objects.filter(slug="sold-shed").first().members.all().delete()
        NotificationRule.objects.all().delete()
        RecipientList.objects.all().delete()
        SoldShedEmailRecipient.objects.all().delete()
        for email in ("One@example.test", "one@example.test", "two@example.test"):
            SoldShedEmailRecipient.objects.create(email=email, name=email)
        migration = importlib.import_module(
            "notifications.migrations.0003_seed_sold_shed_rule"
        )
        migration.copy_recipients(apps, None)
        migration.copy_recipients(apps, None)
        rule = NotificationRule.objects.get(slug="sold-shed")
        self.assertTrue(rule.enabled)
        self.assertEqual(
            [e.lower() for e in rule.recipients()],
            ["one@example.test", "two@example.test"],
        )
        self.assertEqual(SoldShedEmailRecipient.objects.count(), 3)

    def test_repeated_sale_event_sends_once_and_resend_sends_again(self):
        first = send_sold_shed_native_email("shed_sold:1:1", self.shed, user=self.user)
        second = send_sold_shed_native_email("shed_sold:1:1", self.shed, user=self.user)
        self.assertTrue(first["accepted"])
        self.assertFalse(second["accepted"])
        self.assertEqual(len(mail.outbox), 1)

        attempt = OperationalEmailAttempt.objects.get()
        self.assertEqual(attempt.details["rule"], "sold-shed")
        resent = resend_sold_shed_email_from_attempt(attempt, user=self.user)
        self.assertTrue(resent["accepted"])
        self.assertEqual(len(mail.outbox), 2)

    def test_turned_off_rule_leaves_the_sale_working(self):
        NotificationRule.objects.update(enabled=False)
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("sell_shed", args=[self.shed.pk]), {"customer_code": "ABC"}
        )
        self.assertEqual(response.status_code, 200)
        self.shed.refresh_from_db()
        self.assertEqual(self.shed.status, "sold")
        self.assertEqual(mail.outbox, [])

    def test_old_admin_address_opens_the_new_list(self):
        admin = get_user_model().objects.create_superuser("root", password="x")
        self.client.force_login(admin)
        response = self.client.get(
            reverse("admin:inventory_soldshedemailrecipient_changelist"), follow=True
        )
        self.assertContains(response, "Jacob@greenacres.info")
        self.assertEqual(response.status_code, 200)
        rule = NotificationRule.objects.get(slug="sold-shed")
        self.assertContains(
            self.client.get(
                reverse("admin:notifications_notificationrule_change", args=[rule.pk])
            ),
            "Internal sale notice",
        )

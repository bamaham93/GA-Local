"""Ordering a load with the email builder. In-memory mailbox only; invented details."""

import smtplib
from unittest.mock import patch

from django.core import mail
from django.urls import reverse
from inventory.models import NotificationDelivery, ShadeStructure
from inventory.tests.test_order_release import SMTP, ReleaseBase
from notifications.models import EmailTemplate, Person, PersonCategory

SHOP, OFFICE, HAUL = "shop@example.test", "office@example.test", "haul@example.test"


class OrderWithBuilder(ReleaseBase):
    def setUp(self):
        super().setUp()
        for email, slug in (
            (SHOP, "shop"),
            (OFFICE, "back-office"),
            (HAUL, "transport"),
        ):
            person = Person.objects.create(name=slug, email=email)
            person.categories.add(PersonCategory.objects.get(slug=slug))
        self.template = EmailTemplate.objects.get(event_type="load_order")
        self.template.enabled = True
        self.template.save()

    def order(self, release, **extra):
        page = self.client.get(self.url)
        data = {
            "after_delivery": page.context["latest_id"],
            "seen": page.context.get("seen", ""),
            **extra,
        }
        return self.client.post(
            reverse("load_order", args=[release.pk]), data, follow=True
        )

    def test_one_button_sends_each_group_its_own_email(self):
        _, release = self.release(shop_note="Rush LS2")
        response = self.order(release)
        self.assertContains(response, "The load is marked ordered")
        first, second = mail.outbox
        self.assertEqual(sorted(first.to), [OFFICE, SHOP])
        self.assertEqual(
            [a[0] for a in first.attachments], ["Load 2026-41 buildsheets.pdf"]
        )
        self.assertEqual(first.attachments[0][1], self.packet(release))
        self.assertIn("Rush LS2", first.body)
        self.assertEqual(second.to, [HAUL])
        self.assertEqual(
            [a[0] for a in second.attachments],
            ["Load 2026-41 buildsheets.pdf", "Load 2026-41 Loading Brief.pdf"],
        )
        self.assertTrue(second.attachments[1][1].startswith(b"%PDF"))
        self.assertNotIn("reply to confirm", second.body)
        self.load.refresh_from_db()
        self.assertTrue(self.load.ordered)
        self.assertEqual(self.load.brief_sends.get().emails, [HAUL])

    def test_a_double_click_sends_once(self):
        _, release = self.release()
        page = self.client.get(self.url)
        data = {"after_delivery": 0, "seen": page.context["seen"], "again": "yes"}
        for _ in range(2):
            self.client.post(reverse("load_order", args=[release.pk]), data)
        self.assertEqual(len(mail.outbox), 2)

    def test_if_the_shop_fails_nothing_else_goes_out(self):
        _, release = self.release()
        with patch(SMTP, side_effect=smtplib.SMTPServerDisconnected("gone")) as smtp:
            response = self.order(release)
        self.assertEqual(smtp.call_count, 1)
        self.assertContains(response, "no other emails went out")
        self.load.refresh_from_db()
        self.assertFalse(self.load.ordered)
        self.assertFalse(self.load.brief_sends.exists())

    def test_a_failed_copy_keeps_the_order_and_can_be_sent_again(self):
        from django.core.mail.backends.locmem import EmailBackend

        real = EmailBackend.send_messages

        def fail_for_driver(backend, messages):
            if HAUL in messages[0].to:
                raise smtplib.SMTPRecipientsRefused({HAUL: (550, b"no")})
            return real(backend, messages)

        _, release = self.release()
        with patch(SMTP, autospec=True, side_effect=fail_for_driver):
            response = self.order(release)
        self.assertContains(response, "The shop has the order, but")
        self.load.refresh_from_db()
        self.assertTrue(self.load.ordered)
        failed = NotificationDelivery.objects.get(status="failed")
        self.assertContains(response, "Send this one again")
        retry = reverse("load_order_retry", args=[release.pk, failed.pk])
        self.client.post(retry)
        self.client.post(retry)  # a double click
        self.assertEqual([m.to for m in mail.outbox][1:], [[HAUL]])
        self.assertEqual(len(mail.outbox[-1].attachments), 2)
        self.assertNotContains(self.client.get(self.url), "Send this one again")

    def test_a_copy_never_counts_as_the_shop_having_the_order(self):
        _, release = self.release()
        NotificationDelivery.objects.create(
            event_key=f"load_order:{self.load.pk}:{release.pk}:0",
            event_type="load_order",
            channel="email",
            rule_key="load-order:1:2",
            status="sent",
        )
        page = self.client.get(self.url)
        self.assertFalse(page.context["maybe_sent"])
        self.assertFalse(page.context["replaces"])

    def test_revisions_warn_everyone_with_buildsheets_whatever_the_layout(self):
        _, release = self.release()
        self.order(release)
        self.template.sections.filter(kind="text").delete()
        self.template.sections.filter(part="order_note").delete()
        mail.outbox.clear()
        self.first.trim_color = "Clay"
        self.first.save()
        self.second.load = None
        self.second.save()
        _, revised = self.release(shop_note="Trim is Clay now")
        self.order(revised, again="yes")
        self.assertEqual(len(mail.outbox), 2)
        for message in mail.outbox:
            self.assertTrue(message.subject.startswith("REVISION 1: "))
            self.assertIn("throw the old ones away", message.body)
            self.assertIn("What changed: Trim is Clay now", message.body)
            self.assertIn("No longer on this load: LS2", message.body)

    def test_leaving_people_out_and_adding_someone_once(self):
        _, release = self.release()
        brief = self.template.sections.get(part="loading_brief").pk
        self.order(
            release,
            skip=[OFFICE],
            **{"extra-0-who": "one@example.test", "extra-0-section": [brief]},
        )
        sent = {tuple(m.to): [a[0] for a in m.attachments] for m in mail.outbox}
        self.assertEqual(sent[(SHOP,)], ["Load 2026-41 buildsheets.pdf"])
        self.assertEqual(
            sent[("one@example.test",)], ["Load 2026-41 Loading Brief.pdf"]
        )

    def test_nothing_goes_out_without_the_shop_or_after_a_change(self):
        _, release = self.release()
        self.assertContains(self.order(release, skip=[SHOP]), "not reach the shop")
        page = self.client.get(self.url)
        Person.objects.create(name="Late", email="late@example.test").categories.add(
            PersonCategory.objects.get(slug="shop")
        )
        response = self.client.post(
            reverse("load_order", args=[release.pk]),
            {"after_delivery": 0, "seen": page.context["seen"]},
            follow=True,
        )
        self.assertContains(response, "changed after you opened this page")
        Person.objects.filter(categories__slug="shop").update(active=False)
        self.assertNotContains(self.client.get(self.url), "Order this load</button>")
        self.assertEqual(mail.outbox, [])

    def test_a_failed_brief_sends_nothing_at_all(self):
        _, release = self.release()
        with patch(
            "delivery.services.loading_guide.build_loading_guide", side_effect=OSError
        ):
            response = self.order(release)
        self.assertContains(response, "The emails could not be made. Nothing was sent")
        self.assertEqual(mail.outbox, [])

    def test_turning_the_builder_off_brings_back_the_old_email(self):
        self.template.enabled = False
        self.template.save()
        self.turn_on()
        _, release = self.release()
        self.order(release)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Please reply to confirm", mail.outbox[0].body)

    def test_shade_structures_can_be_listed(self):
        ShadeStructure.objects.create(
            serial="SS77", width="10", length="12", load=self.load
        )
        self.template.sections.create(kind="part", part="shade_structures", position=9)
        _, release = self.release()
        self.order(release)
        self.assertIn("SS77", mail.outbox[0].body)

    def test_readiness_asks_about_the_shop(self):
        url = reverse("load_order_readiness", args=[self.load.pk])
        self.assertNotContains(self.client.get(url), "No one in the Shop category")
        Person.objects.filter(categories__slug="shop").update(email="")
        self.assertContains(self.client.get(url), "No one in the Shop category")

    def test_a_test_email_goes_only_to_the_person_asking(self):
        self.user.is_superuser = True
        self.user.save()
        url = reverse("notifications:email_test", args=[self.template.pk])
        response = self.client.post(url, follow=True)  # nothing released yet
        self.assertContains(response, "Sent 2 test emails to planner@example.test")
        self.assertEqual(
            {tuple(m.to) for m in mail.outbox}, {("planner@example.test",)}
        )
        self.assertTrue(all(m.subject.startswith("TEST: ") for m in mail.outbox))
        self.assertIn("Nothing was ordered", mail.outbox[0].body)
        self.load.refresh_from_db()
        self.assertFalse(self.load.ordered)
        self.assertFalse(self.client.get(self.url).context["history"])

    def _failed_copy(self, release):
        from django.core.mail.backends.locmem import EmailBackend

        real = EmailBackend.send_messages

        def fail_for_driver(backend, messages):
            if HAUL in messages[0].to:
                raise smtplib.SMTPRecipientsRefused({HAUL: (550, b"no")})
            return real(backend, messages)

        with patch(SMTP, autospec=True, side_effect=fail_for_driver):
            self.order(release)
        return NotificationDelivery.objects.get(status="failed")

    def test_an_old_page_cannot_resend_outdated_buildsheets(self):
        _, release = self.release()
        failed = self._failed_copy(release)
        retry = reverse("load_order_retry", args=[release.pk, failed.pk])
        mail.outbox.clear()
        self.first.trim_color = "Clay"
        self.first.save()
        response = self.client.post(retry, follow=True)
        self.assertContains(response, "The load changed after this packet")
        self.release(shop_note="Trim is Clay now")
        response = self.client.post(retry, follow=True)
        self.assertContains(response, "There is a newer release")
        self.assertEqual(mail.outbox, [])

    def test_a_failed_copy_of_a_long_email_can_be_sent_again(self):
        for number in range(22):
            self.template.sections.create(
                pk=100000 + number, kind="text", text="More", position=20 + number
            )
        _, release = self.release()
        failed = self._failed_copy(release)
        self.assertGreater(len(failed.rule_key), 80)
        self.client.post(reverse("load_order_retry", args=[release.pk, failed.pk]))
        self.assertEqual(mail.outbox[-1].to, [HAUL])

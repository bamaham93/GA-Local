"""Load-ordered email (issue #651). Uses the in-memory mailbox only."""

import re
from datetime import date
from io import BytesIO
from unittest.mock import patch

from accounts.models import UserEmailCredential
from cryptography.fernet import Fernet
from delivery.services.load_image import render_load_image
from delivery.services.load_ordered_email import (
    load_ordered_rule,
    render_load_ordered_message,
)
from delivery.services.load_summary import load_footprint
from delivery.views import _build_review_plan
from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from inventory.models import (
    ExtraLoadItem,
    NotificationDelivery,
    OperationalEmailAttempt,
    Shed,
    TruckLoad,
)
from notifications.models import RecipientListMember
from PIL import Image

DRIVER, DISPATCH, SPARE = (
    "driver@example.test",
    "dispatch@example.test",
    "x@example.test",
)
RENDER = "delivery.services.load_ordered_email.render_load_image"


@override_settings(CROSSCUT_CREDENTIAL_ENCRYPTION_KEY=Fernet.generate_key().decode())
class LoadOrderedEmailTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            "planner", password="x", is_staff=True
        )
        credential = UserEmailCredential(
            user=self.user, sender_email="planner@example.test", is_enabled=True
        )
        credential.set_app_password("app password")
        credential.save()
        self.client.force_login(self.user)
        self.load = TruckLoad.objects.create(
            year=2026,
            load_number=41,
            ordered=True,
            order_date=date(2026, 12, 1),
            pickup_date=date(2026, 12, 29),
            notes="Call before arrival",
        )
        self.top = self.shed("LS264171", "10", "10", deck="top", notes="Fragile trim")
        self.low = self.shed("LS264170", "8", "16", deck="lower", NED=True)
        self.url = reverse("load_ordered_email", args=[self.load.pk])
        self.rule = load_ordered_rule()
        self.add(self.rule.recipient_list, DISPATCH)

    def shed(self, serial, width, length, deck=None, **extra):
        values = {
            "style": "Class",
            "status": "ordd",
            "customer_code": "CUST1",
            "load": self.load,
            **extra,
        }
        return Shed.objects.create(
            serial=serial,
            width=width,
            length=length,
            planner_assigned_deck=deck,
            **values,
        )

    def add(self, recipient_list, email, active=True):
        RecipientListMember.objects.create(
            recipient_list=recipient_list, email=email, active=active
        )

    def form(self, **extra):
        page = self.client.get(self.url)
        return {
            "after_delivery": page.context["latest_id"],
            "fingerprint": page.context["fingerprint"],
            **extra,
        }

    # --- sending -----------------------------------------------------------

    def test_preview_and_ordering_never_send(self):
        self.client.get(self.url)
        self.client.post(reverse("mark_load_ordered", args=[self.load.pk]))
        self.client.get(reverse("review_load", args=[self.load.pk]))
        self.assertEqual(mail.outbox, [])
        self.assertFalse(NotificationDelivery.objects.exists())

    def test_sends_what_was_previewed_and_keeps_the_record(self):
        page = self.client.get(self.url)
        self.client.post(
            self.url,
            {"after_delivery": 0, "fingerprint": page.context["fingerprint"]},
        )
        sent = mail.outbox[0]
        self.assertEqual(sent.to, [DISPATCH])
        self.assertEqual(sent.body, page.context["message"].body)
        self.assertEqual(sent.alternatives[0][0], page.context["message"].html_body)
        delivery = NotificationDelivery.objects.get()
        self.assertEqual(
            (delivery.status, delivery.actor, delivery.recipients),
            ("sent", self.user, [DISPATCH]),
        )
        attempt = OperationalEmailAttempt.objects.get()
        self.assertEqual(attempt.details["load_id"], self.load.pk)

        # The picture is embedded and also attached as a file.
        raw = sent.message()
        images = [p for p in raw.walk() if p.get_content_type() == "image/png"]
        self.assertEqual(len(images), 2)
        self.assertEqual(images[0]["Content-ID"], "<trailer-plan@crosscut>")
        self.assertIn("cid:trailer-plan@crosscut", sent.alternatives[0][0])
        self.assertEqual(images[1].get_filename(), "Load-2026-41-trailer-plan.png")
        self.assertEqual(
            images[0].get_payload(decode=True), images[1].get_payload(decode=True)
        )

    def test_repeated_submission_sends_once_and_resend_is_deliberate(self):
        form = self.form()
        self.client.post(self.url, form)
        again = self.client.post(self.url, form)
        self.assertEqual(again.status_code, 409)
        self.assertEqual(len(mail.outbox), 1)

        unconfirmed = self.client.post(self.url, self.form())
        self.assertEqual(unconfirmed.status_code, 409)
        self.assertEqual(len(mail.outbox), 1)

        self.client.post(self.url, self.form(resend="yes"))
        self.assertEqual(len(mail.outbox), 2)

    def test_two_people_sending_at_the_same_moment_send_once(self):
        """Both read the same history; the shared occurrence key decides."""
        from delivery.services import load_ordered_email as service

        message = render_load_ordered_message(self.load)
        results = [
            service.send_load_ordered_email(
                self.load,
                user=self.user,
                rule=self.rule,
                message=message,
                optional=[],
                after_delivery=0,
            )
            for _ in range(2)
        ]
        self.assertEqual([r.duplicate for r in results], [False, True])
        self.assertEqual(len(mail.outbox), 1)

    def test_optional_recipients_apply_to_one_send(self):
        optional = self.rule.optional_recipient_list
        self.add(optional, DRIVER)
        self.add(optional, SPARE)
        self.add(optional, DISPATCH.upper())  # already always included
        self.add(optional, "paused@example.test", active=False)
        page = self.client.get(self.url)
        self.assertEqual(page.context["optional"], [DRIVER, SPARE])
        self.assertEqual(page.context["chosen"], set())

        self.client.post(self.url, self.form(optional=[DRIVER, DRIVER]))
        self.assertEqual(mail.outbox[0].to, [DISPATCH, DRIVER])
        self.client.post(self.url, self.form(resend="yes"))
        self.assertEqual(mail.outbox[1].to, [DISPATCH])

    def test_rejected_without_sending(self):
        self.add(self.rule.optional_recipient_list, DRIVER)
        form = self.form(optional=["stranger@example.test"])
        self.assertEqual(self.client.post(self.url, form).status_code, 409)

        form = self.form()
        self.load.ordered = False
        self.load.save()
        self.assertRedirects(
            self.client.post(self.url, form),
            reverse("review_load", args=[self.load.pk]),
        )
        self.load.ordered = True
        self.load.save()

        self.client.force_login(get_user_model().objects.create_user("sales"))
        self.assertEqual(self.client.post(self.url, form).status_code, 403)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.post(self.url, form).status_code, 302)
        self.assertEqual(mail.outbox, [])

    def test_no_recipients_or_rule_off_cannot_send(self):
        form = self.form()
        self.rule.recipient_list.members.all().delete()
        page = self.client.get(self.url)
        self.assertContains(page, "No recipients are set up")
        self.assertNotContains(page, "Send email</button>")
        self.assertEqual(self.client.post(self.url, form).status_code, 409)
        self.add(self.rule.recipient_list, DISPATCH)
        self.rule.enabled = False
        self.rule.save()
        self.assertEqual(self.client.post(self.url, form).status_code, 409)
        self.assertEqual(mail.outbox, [])

    def test_changed_layout_needs_a_new_look(self):
        form = self.form()
        self.low.planner_assigned_deck = "top"
        self.low.save()
        response = self.client.post(self.url, form)
        self.assertContains(response, "updated preview", status_code=409)
        self.assertEqual(mail.outbox, [])

    def test_picture_failure_is_shown_and_blocks_sending(self):
        form = self.form()
        with patch(RENDER, side_effect=OSError("no font")):
            self.assertContains(self.client.get(self.url), "could not be created")
            self.assertEqual(self.client.post(self.url, form).status_code, 409)
        self.assertEqual(mail.outbox, [])

    def test_smtp_failure_and_unknown_outcome_leave_the_order_alone(self):
        send = "django.core.mail.backends.locmem.EmailBackend.send_messages"
        connect = "django.core.mail.backends.locmem.EmailBackend.open"
        for target, status in ((send, "uncertain"), (connect, "failed")):
            NotificationDelivery.objects.all().delete()
            with patch(target, side_effect=TimeoutError("slow")):
                self.client.post(self.url, self.form())
            self.assertEqual(NotificationDelivery.objects.get().status, status)
            self.load.refresh_from_db()
            self.assertTrue(self.load.ordered)
        # A definite failure can be tried again without the resend confirmation.
        self.client.post(self.url, self.form())
        self.assertEqual(len(mail.outbox), 1)

    # --- content -----------------------------------------------------------

    def test_header_uses_load_list_figures_and_saved_pickup_date(self):
        message = render_load_ordered_message(self.load)
        width, length = load_footprint(self.load)
        self.assertEqual((width, length), (10, 26))
        listing = self.client.get(reverse("loads"))
        load = next(x for x in listing.context["truck_loads"] if x.pk == self.load.pk)
        self.assertEqual(load.summary_total_feet, length)
        self.assertIn("Pickup: December 29, 2026", message.body)
        self.assertIn("Length: 26 ft", message.body)
        self.assertEqual(message.body.count("Call before arrival"), 1)
        TruckLoad.objects.filter(pk=self.load.pk).update(pickup_date=None)
        self.load.refresh_from_db()
        self.assertIn("Pickup: Not set", render_load_ordered_message(self.load).body)

    def test_shed_blocks_and_order(self):
        html = render_load_ordered_message(self.load).html_body
        self.assertLess(html.index("Pickup:"), html.index("<img"))
        self.assertLess(html.index("<img"), html.index("LS264171</td>"))
        self.assertLess(html.index("LS264171</td>"), html.index("LS264170</td>"))
        self.assertIn("Deluxe Classic", html)
        self.assertIn("Signature Classic", html)
        self.assertEqual(html.count("<strong>Notes:</strong>"), 1)
        for absent in ("~JMM", "hecklist", "<script", "http", "Siding"):
            self.assertNotIn(absent, html)

    def test_extra_items_get_one_card_each_wherever_they_are(self):
        other = self.shed("LS264172", "10", "12", deck="lower")
        inside = ExtraLoadItem.objects.create(
            name="Chair boxes",
            load=self.load,
            width="4",
            length="6",
            notes="<b>Top</b>",
        )
        inside.contained_in_sheds.set([self.low, other])
        ExtraLoadItem.objects.create(name="Pergola posts", load=self.load)
        ExtraLoadItem.objects.create(
            name="Swing", load=self.load, width="4", length="5"
        )
        ExtraLoadItem.objects.create(
            name="Old order", load=self.load, length="5", cancelled=True
        )
        message = render_load_ordered_message(self.load)
        html = message.html_body
        self.assertEqual(html.count("Chair boxes"), 1)
        self.assertIn("Inside LS264170, LS264172", html)
        self.assertIn("&lt;b&gt;Top", html)
        self.assertIn("<b>Top</b>", message.body)
        self.assertIn("On the lower deck (L3)", html)
        self.assertRegex(message.body, r"Pergola posts\n\s+Placement: Not placed")
        self.assertNotIn("Old order", html)

    def test_unplaced_shed_is_named_and_not_drawn(self):
        self.shed("LS264199", "14", "36")
        plan = _build_review_plan(self.load)[-1]
        self.assertEqual(plan["unplaced"], ["LS264199"])
        message = render_load_ordered_message(self.load)
        self.assertIn("Not placed on the trailer plan", message.body)

    def test_picture_follows_the_saved_plan(self):
        plan = _build_review_plan(self.load)[-1]
        first = render_load_image(plan, "Load")
        self.assertEqual(first, render_load_image(plan, "Load"))
        picture = Image.open(BytesIO(first))
        self.assertEqual((picture.format, picture.width), ("PNG", 1200))
        self.assertLess(len(first), 600_000)
        self.low.planner_assigned_deck = "top"
        self.low.save()
        self.assertNotEqual(
            first, render_load_image(_build_review_plan(self.load)[-1], "Load")
        )

    def test_review_page_offers_the_button_only_when_ordered_and_allowed(self):
        review = reverse("review_load", args=[self.load.pk])
        label = "Send Load Ordered Email"
        self.assertContains(self.client.get(review), label)
        TruckLoad.objects.filter(pk=self.load.pk).update(ordered=False)
        self.assertNotContains(self.client.get(review), label)
        TruckLoad.objects.filter(pk=self.load.pk).update(ordered=True)
        self.client.force_login(get_user_model().objects.create_user("sales"))
        self.assertNotContains(self.client.get(review), label)

    def test_preview_matches_with_a_browser_readable_picture(self):
        page = self.client.get(self.url)
        self.assertNotIn("cid:", page.context["preview"])
        self.assertTrue(
            re.search(r"data:image/png;base64,\w+", page.context["preview"])
        )

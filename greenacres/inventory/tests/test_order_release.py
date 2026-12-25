"""Release a load, then order from it (issue #686). In-memory mailbox only.

All order details here are invented.
"""

import smtplib
from datetime import date, datetime, timezone
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from accounts.models import UserEmailCredential
from cryptography.fernet import Fernet
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from inventory.models import (
    LoadRelease,
    NotificationDelivery,
    Shed,
    ShedSheet,
    TruckLoad,
)
from inventory.services.order_release import order_rule, store_today
from notifications.models import RecipientListMember
from pypdf import PdfReader

SHOP, COPY = "shop@example.test", "copy@example.test"
SMTP = "django.core.mail.backends.locmem.EmailBackend.send_messages"


def text(data):
    return [page.extract_text() for page in PdfReader(BytesIO(data)).pages]


@override_settings(CROSSCUT_CREDENTIAL_ENCRYPTION_KEY=Fernet.generate_key().decode())
class ReleaseBase(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("planner", is_staff=True)
        credential = UserEmailCredential(
            user=self.user, sender_email="planner@example.test", is_enabled=True
        )
        credential.set_app_password("app password")
        credential.save()
        self.client.force_login(self.user)
        self.load = TruckLoad.objects.create(
            year=2026, load_number=41, pickup_date=date(2027, 1, 20)
        )
        self.first = self.shed("LS1", "10")
        self.second = self.shed("LS2", "12")
        self.url = reverse("load_release", args=[self.load.pk])

    def shed(self, serial, length, **extra):
        return Shed.objects.create(
            serial=serial,
            width="10",
            length=length,
            style="AFram",
            status="toord",
            customer_code="GAGA",
            siding_color="Clay",
            trim_color="Whi",
            roofing_color="CGray",
            load=self.load,
            **extra,
        )

    def turn_on(self):
        rule = order_rule()
        rule.enabled = True
        rule.save()
        for recipients, address in (
            (rule.recipient_list, SHOP),
            (rule.optional_recipient_list, COPY),
        ):
            RecipientListMember.objects.create(
                recipient_list=recipients, email=address
            )

    def release(self, **extra):
        page = self.client.get(self.url)
        data = {
            "token": page.context["token"],
            "order_date": "2026-12-28",
            "reason": "Reviewed by phone",
            **extra,
        }
        response = self.client.post(self.url, data)
        return response, LoadRelease.objects.first()

    def order(self, release, **extra):
        page = self.client.get(self.url)
        return self.client.post(
            reverse("load_order", args=[release.pk]),
            {"after_delivery": page.context["latest_id"], **extra},
            follow=True,
        )

    def packet(self, release):
        return self.client.get(reverse("load_release_pdf", args=[release.pk])).content


class ReleaseTests(ReleaseBase):
    def test_releasing_only_locks_the_packet(self):
        self.turn_on()
        response, release = self.release(shop_note="Match <LS1> trim & doors")
        self.assertRedirects(response, self.url)
        self.load.refresh_from_db()
        self.assertFalse(self.load.ordered)
        self.assertEqual(
            set(Shed.objects.values_list("status", "order_date")), {("toord", None)}
        )
        self.assertEqual(mail.outbox, [])
        self.assertFalse(NotificationDelivery.objects.exists())
        pages = text(self.packet(release))
        self.assertIn("Load 2026-41", pages[0])
        self.assertIn("Match <LS1> trim & doors", pages[0])
        self.assertNotIn("REVISION", pages[0])
        self.assertEqual(len(pages), release.pages)
        self.assertIn("12/28/2026", pages[release.contents[0]["page"] - 1])
        self.assertLess(len(self.packet(release)), 3 * 1024 * 1024)

    def test_the_packet_does_not_change_when_the_load_does(self):
        _, release = self.release()
        before = self.packet(release)
        Shed.objects.filter(pk=self.first.pk).update(siding_color="Blue")
        self.assertEqual(self.packet(release), before)
        page = self.client.get(self.url)
        self.assertTrue(page.context["changed"])
        self.assertEqual(page.context["changes"], ["LS1 (changed)"])
        # The trailer plan is not the shop's business.
        Shed.objects.filter(pk=self.first.pk).update(siding_color="Clay")
        Shed.objects.update(planner_assigned_deck="top")
        self.assertFalse(self.client.get(self.url).context["changed"])

    def test_open_problems_need_a_reason_and_are_kept(self):
        response, release = self.release(reason="")
        self.assertEqual(response.status_code, 422)
        self.assertIsNone(release)
        _, release = self.release()
        self.assertEqual(release.reason, "Reviewed by phone")
        self.assertIn("LS1", {item["subject"] for item in release.problems})

    def test_an_outdated_page_releases_nothing(self):
        token = self.client.get(self.url).context["token"]
        Shed.objects.filter(pk=self.first.pk).update(siding_color="Blue")
        response = self.client.post(
            self.url, {"token": token, "order_date": "2026-12-28", "reason": "x"}
        )
        self.assertEqual(response.status_code, 409)
        self.assertFalse(LoadRelease.objects.exists())
        self.assertEqual(list(Path(settings.ORDER_PACKET_DIR).glob("*")), [])

    def test_a_failed_buildsheet_releases_nothing(self):
        target = "inventory.services.order_release.final_buildsheet"
        with patch(target, side_effect=OSError("no font")):
            response, release = self.release()
        self.assertContains(response, "nothing was released", status_code=422)
        self.assertIsNone(release)

    def test_the_old_way_still_works_after_a_release(self):
        self.release()
        self.client.post(reverse("mark_load_ordered", args=[self.load.pk]))
        self.assertEqual(set(Shed.objects.values_list("status", flat=True)), {"ordd"})
        self.assertEqual(mail.outbox, [])
        self.assertFalse(self.client.get(self.url).context["changed"])

    def test_only_load_staff_can_use_it(self):
        _, release = self.release()
        self.client.force_login(get_user_model().objects.create_user("visitor"))
        order = reverse("load_order", args=[release.pk])
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url).status_code, 403)
        self.assertEqual(self.client.post(order).status_code, 403)

    def test_the_page_survives_a_deleted_account(self):
        self.release()
        LoadRelease.objects.update(released_by=None)
        self.assertContains(self.client.get(self.url), "Former user")

    def test_deluxe_is_said_once(self):
        Shed.objects.filter(pk=self.first.pk).update(NED=True)
        _, release = self.release()
        styles = {row["serial"]: row["style"] for row in release.contents}
        self.assertEqual(styles, {"LS1": "Deluxe A-Frame", "LS2": "Signature A-Frame"})

    def test_the_date_follows_the_store_clock(self):
        late = datetime(2026, 12, 26, 2, 0, tzinfo=timezone.utc)  # 9 PM on the 25th
        with patch("django.utils.timezone.now", return_value=late):
            self.assertEqual(store_today(), date(2026, 12, 25))


class OrderTests(ReleaseBase):
    def setUp(self):
        super().setUp()
        self.turn_on()

    def test_one_button_sends_the_released_packet_and_marks_it_ordered(self):
        _, release = self.release(shop_note="Rush LS2")
        self.order(release, optional=[COPY])
        sent = mail.outbox[0]
        self.assertEqual(sent.to, [SHOP, COPY])
        self.assertEqual(sent.subject, "Green Acres shed order, Load 2026-41")
        self.assertIn("Rush LS2", sent.body)
        self.assertNotIn("GAGA", sent.body)
        name, data, kind = sent.attachments[0]
        self.assertEqual(
            (name, kind), ("Load 2026-41 buildsheets.pdf", "application/pdf")
        )
        self.assertEqual(data, self.packet(release))
        self.load.refresh_from_db()
        self.assertEqual((self.load.ordered, self.load.order_date), (True, store_today()))
        self.assertEqual(set(Shed.objects.values_list("status", flat=True)), {"ordd"})
        release.refresh_from_db()
        self.assertEqual(release.ordered_by, self.user)

    def test_a_double_click_orders_once(self):
        _, release = self.release()
        url = reverse("load_order", args=[release.pk])
        for _ in range(2):
            self.client.post(url, {"after_delivery": 0})
        self.client.post(url, {"after_delivery": 0, "again": "yes"})
        self.assertEqual(len(mail.outbox), 1)

    def test_a_failed_or_unclear_send_marks_nothing(self):
        _, release = self.release()
        with patch(SMTP, side_effect=smtplib.SMTPServerDisconnected("gone")):
            page = self.order(release)
        self.assertContains(page, "was not marked ordered")
        self.load.refresh_from_db()
        self.assertFalse(self.load.ordered)
        # It may have arrived, so trying again needs a second yes.
        self.order(release)
        self.assertEqual(mail.outbox, [])
        self.order(release, again="yes")
        self.assertEqual(len(mail.outbox), 1)
        self.load.refresh_from_db()
        self.assertTrue(self.load.ordered)

    def test_nothing_is_sent_from_an_outdated_or_damaged_packet(self):
        _, old = self.release()
        _, release = self.release()
        self.order(old)
        Shed.objects.filter(pk=self.first.pk).update(siding_color="Blue")
        self.order(release)
        Shed.objects.filter(pk=self.first.pk).update(siding_color="Clay")
        path = Path(settings.ORDER_PACKET_DIR) / release.file_name
        path.write_bytes(b"%PDF other")
        self.assertContains(self.order(release), "missing or damaged")
        path.unlink()
        self.assertContains(self.order(release), "missing or damaged")
        self.assertEqual(mail.outbox, [])
        self.assertFalse(NotificationDelivery.objects.exists())

    def test_the_email_is_off_until_someone_turns_it_on(self):
        rule = order_rule()
        rule.enabled = False
        rule.save()
        _, release = self.release()
        self.assertContains(self.client.get(self.url), "turned off")
        self.order(release)
        self.assertEqual(mail.outbox, [])

    def test_optional_addresses_must_be_on_the_list(self):
        _, release = self.release()
        self.order(release, optional=["stranger@example.test"])
        self.assertEqual(mail.outbox, [])

    def test_a_load_ordered_by_hand_is_not_sent_by_accident(self):
        _, release = self.release()
        self.client.post(reverse("mark_load_ordered", args=[self.load.pk]))
        self.order(release)
        self.assertEqual(mail.outbox, [])


class RevisionTests(ReleaseBase):
    def setUp(self):
        super().setUp()
        self.turn_on()

    def test_a_change_after_ordering_resends_everything_marked_as_a_revision(self):
        _, release = self.release()
        self.order(release)
        TruckLoad.objects.update(order_date=date(2026, 12, 1))
        Shed.objects.filter(pk=self.first.pk).delete()
        Shed.objects.filter(pk=self.second.pk).update(trim_color="Blue")
        self.shed("LS3", "8")
        self.shed("LS0", "8")
        response, _ = self.release()
        self.assertEqual(response.status_code, 422)  # says what changed first
        _, revised = self.release(shop_note="LS2 trim is now blue")
        self.assertEqual((revised.number, revised.revision), (2, 1))
        self.assertEqual(revised.removed, ["LS1"])
        cover = text(self.packet(revised))[0]
        for words in ("REVISION 1", "throw the old ones", "LS2 trim is now blue"):
            self.assertIn(words, " ".join(cover.split()))
        self.assertIn("No longer on this load: LS1", " ".join(cover.split()))
        self.order(revised, again="yes")
        sent = mail.outbox[-1]
        self.assertTrue(sent.subject.startswith("REVISION 1: "))
        self.assertIn("LS2: 10 x 12 Signature A-Frame (changed)", sent.body)
        self.assertIn("LS3: 10 x 8 Signature A-Frame (new)", sent.body)
        self.load.refresh_from_db()
        self.assertEqual(self.load.order_date, date(2026, 12, 1))
        self.assertEqual(Shed.objects.get(serial="LS3").order_date, store_today())

    def test_changed_sheds_come_first(self):
        _, release = self.release()
        self.order(release)
        Shed.objects.filter(pk=self.second.pk).update(trim_color="Blue")
        _, revised = self.release(shop_note="LS2")
        rows = [(row["serial"], row["status"]) for row in revised.contents]
        self.assertEqual(rows, [("LS2", "Changed"), ("LS1", "Same")])

    def test_releasing_again_before_ordering_is_not_a_revision(self):
        self.release()
        ShedSheet.objects.create(
            shed=self.first, kind="extra", pdf=self.pdf(), pages=1, fingerprint="x"
        )
        self.assertTrue(self.client.get(self.url).context["changed"])
        _, second = self.release()
        self.assertEqual((second.number, second.revision), (2, 0))
        self.assertIn("BY HAND", " ".join(text(self.packet(second))))

    def test_a_load_already_ordered_the_old_way_starts_at_revision_one(self):
        self.client.post(reverse("mark_load_ordered", args=[self.load.pk]))
        _, release = self.release(shop_note="First packet from CrossCut")
        self.assertEqual(release.revision, 1)
        self.assertIn("REVISION 1", text(self.packet(release))[0])

    def pdf(self):
        from reportlab.pdfgen import canvas

        output = BytesIO()
        drawing = canvas.Canvas(output)
        drawing.drawString(72, 700, "BY HAND")
        drawing.save()
        return output.getvalue()

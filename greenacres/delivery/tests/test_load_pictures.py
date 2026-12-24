"""Browser-drawn pictures in the loading guide and load email. In-memory mailbox only."""

import base64
import re
from datetime import date
from io import BytesIO

from accounts.models import UserEmailCredential
from cryptography.fernet import Fernet
from delivery.services.load_ordered_email import load_ordered_rule
from delivery.services.load_pictures import (
    MAX_SIDE,
    PREFIX,
    BadPicture,
    load_drawing,
    read_picture,
)
from django.contrib.auth import get_user_model
from django.core import mail
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from inventory.models import NotificationDelivery, Shed, TruckLoad
from notifications.models import RecipientListMember
from PIL import Image
from pypdf import PdfReader


def data_url(size=(400, 160), color="#335577", kind="JPEG", prefix=PREFIX):
    output = BytesIO()
    Image.new("RGB", size, color).save(output, format=kind)
    return prefix + base64.b64encode(output.getvalue()).decode()


class ReadPictureTests(SimpleTestCase):
    def test_only_reasonable_jpegs_are_accepted(self):
        self.assertTrue(read_picture(data_url()).startswith(b"\xff\xd8"))
        for bad in (
            None,
            "",
            "https://example.test/picture.jpg",
            PREFIX,
            PREFIX + "not base64!",
            PREFIX + base64.b64encode(b"<svg onload=alert(1)>").decode(),
            data_url(kind="PNG"),
            data_url(prefix="data:text/html;base64,"),
            data_url(size=(MAX_SIDE + 1, 10)),
        ):
            with self.subTest(bad=str(bad)[:40]), self.assertRaises(BadPicture):
                read_picture(bad)


@override_settings(CROSSCUT_CREDENTIAL_ENCRYPTION_KEY=Fernet.generate_key().decode())
class LoadPictureTests(TestCase):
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
            year=2026, load_number=52, ordered=True, order_date=date(2026, 12, 1)
        )
        self.shed = Shed.objects.create(
            serial="PIC-1",
            style="AFram",
            width="10",
            length="12",
            status="ordd",
            roofing_color="CGray",
            planner_assigned_deck="lower",
            load=self.load,
        )
        RecipientListMember.objects.create(
            recipient_list=load_ordered_rule().recipient_list,
            email="dispatch@example.test",
        )
        self.url = reverse("load_ordered_email", args=[self.load.pk])
        self.guide = reverse("loading_guide_pdf", args=[self.load.pk])

    def key(self):
        return load_drawing(self.load)["key"]

    def preview(self, **extra):
        return self.client.post(
            self.url,
            {"step": "preview", "key": self.key(), "picture": data_url(), **extra},
        )

    def send(self, page, **changes):
        context = page.context
        fields = {
            "after_delivery": context["latest_id"],
            "fingerprint": context["fingerprint"],
            "picture": context["picture"],
            "picture_signature": context["picture_signature"],
        }
        return self.client.post(self.url, {**fields, **changes})

    def test_the_key_follows_the_plan_and_the_shed(self):
        before = self.key()
        self.assertEqual(before, self.key())
        Shed.objects.filter(pk=self.shed.pk).update(NED=True)
        changed = self.key()
        self.assertNotEqual(before, changed)
        Shed.objects.filter(pk=self.shed.pk).update(planner_assigned_deck="top")
        self.assertNotEqual(changed, self.key())

    def test_the_sent_picture_is_the_previewed_one(self):
        page = self.preview()
        self.assertEqual(page.status_code, 200)
        self.assertEqual(len(mail.outbox), 0)
        self.assertFalse(page.context["draw_picture"])
        self.assertRedirects(
            self.send(page), reverse("review_load", args=[self.load.pk])
        )
        self.assertEqual(len(mail.outbox), 1)
        shown = base64.b64decode(page.context["picture"])
        name, content, kind = next(
            item for item in mail.outbox[0].attachments if isinstance(item, tuple)
        )
        self.assertEqual((content, kind), (shown, "image/jpeg"))
        self.assertTrue(name.endswith(".jpg"))

    def test_a_swapped_or_outdated_picture_is_not_sent(self):
        page = self.preview()
        other = base64.b64encode(read_picture(data_url(color="#ff0000"))).decode()
        self.assertEqual(self.send(page, picture=other).status_code, 409)
        self.assertEqual(self.send(page, picture_signature="x").status_code, 409)
        Shed.objects.filter(pk=self.shed.pk).update(trim_color="Whi")
        response = self.send(page)
        self.assertContains(response, "Nothing was sent", status_code=409)
        # The browser is asked to draw again, and the reason stays on screen.
        self.assertTrue(response.context["draw_picture"])
        self.assertContains(self.preview(changed="1"), "Nothing was sent")
        self.assertEqual(len(mail.outbox), 0)
        self.assertFalse(NotificationDelivery.objects.exists())

    def test_drawing_is_asked_for_once(self):
        self.assertTrue(self.client.get(self.url).context["draw_picture"])
        stale = self.preview(key="0" * 64)
        self.assertFalse(stale.context["draw_picture"])
        bad = self.preview(picture="data:text/html;base64,AAAA")
        self.assertContains(bad, "so this is the schematic")
        self.assertRegex(bad.context["preview"], r"data:image/png;base64,\w+")

    def test_the_schematic_can_still_be_sent(self):
        page = self.client.get(self.url)
        self.assertEqual(page.context["picture"], "")
        self.send(page)
        self.assertEqual(len(mail.outbox), 1)

    def test_guide_pictures(self):
        def pages(response):
            self.assertEqual(response["Content-Type"], "application/pdf")
            pdf = PdfReader(BytesIO(b"".join(response.streaming_content)))
            return [len(page.images) for page in pdf.pages]

        fields = {"key": self.key(), "side": data_url(), "view": data_url()}
        self.assertEqual(pages(self.client.get(self.guide)), [0])
        self.assertEqual(pages(self.client.post(self.guide, fields)), [1, 1])
        self.assertEqual(
            pages(self.client.post(self.guide, {**fields, "view": "bad"})), [0]
        )
        stale = self.client.post(self.guide, {**fields, "key": "old"})
        self.assertRedirects(stale, reverse("review_load", args=[self.load.pk]))

    def test_guide_says_how_each_shed_faces(self):
        response = self.client.get(self.guide)
        text = PdfReader(BytesIO(b"".join(response.streaming_content))).pages[0]
        self.assertTrue(re.search(r"Not\s+known", text.extract_text()))

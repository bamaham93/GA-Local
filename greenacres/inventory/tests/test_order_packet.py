"""Going ahead with a note, hand-drawn sheets and the running list (issue #686).

All order details here are invented.
"""

from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from inventory.models import OrderGap, OrderNote, Shed, ShedSheet, TruckLoad
from inventory.services.order_documents import BadSheet, read_sheet
from inventory.services.order_readiness import shed_readiness
from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.annotations import FreeText
from pypdf.generic import DictionaryObject, NameObject, TextStringObject
from reportlab.pdfgen import canvas

from .test_order_readiness import OrderBase


def pdf(*pages):
    output = BytesIO()
    drawing = canvas.Canvas(output, pagesize=(612, 792))
    for text in pages:
        drawing.drawString(72, 700, text)
        drawing.showPage()
    drawing.save()
    return output.getvalue()


def upload(data, name="scan.pdf"):
    return SimpleUploadedFile(name, data)


def text_of(response):
    body = (
        b"".join(response.streaming_content) if response.streaming else response.content
    )
    return [page.extract_text() for page in PdfReader(BytesIO(body)).pages]


class NoteTests(OrderBase):
    def go_ahead(self, key="approved", **extra):
        check = self.check(key)
        return self.client.post(
            reverse("order_note", args=["shed", self.shed.pk]),
            {
                "check": key,
                "problem": check.detail,
                "reason": "correct",
                "note": "Only one of us is in today",
                **extra,
            },
        )

    def state(self):
        return shed_readiness(Shed.objects.get(pk=self.shed.pk)).state

    def test_a_note_clears_the_check_and_says_who_and_why(self):
        self.client.post(self.url, self.answers())
        self.assertEqual(self.state(), "review")
        self.go_ahead()
        check = self.check("approved")
        self.assertFalse(check.open)
        self.assertEqual((check.label, check.state), ("Going ahead", "review"))
        self.assertEqual(self.state(), "ready")
        page = self.client.get(reverse("order_readiness"))
        self.assertContains(page, "Only one of us is in today")
        self.assertContains(page, "Pat Lee")
        self.client.post(reverse("order_note_withdraw", args=[check.note.pk]))
        self.assertTrue(self.check("approved").open)
        self.assertEqual(OrderNote.objects.count(), 1)

    def test_a_note_stops_counting_when_the_problem_changes(self):
        windows = self.option("SOW1827", "18x27 Window", 2)
        self.go_ahead("placed")
        self.assertFalse(self.check("placed").open)
        self.place(windows, "front", 3)
        self.assertTrue(self.check("placed").open)
        # An uncompared shed reads the same after an edit, so the edit itself counts.
        self.go_ahead("verified")
        self.assertFalse(self.check("verified").open)
        Shed.objects.update(siding_color="Blue")
        self.assertTrue(self.check("verified").open)

    def test_incomplete_stale_or_needless_notes_are_not_saved(self):
        for extra in (
            {"note": " "},
            {"reason": ""},
            {"reason": "gap"},
            {"problem": "Something else"},
        ):
            self.go_ahead(**extra)
        self.go_ahead("details")  # nothing is wrong there
        self.assertFalse(OrderNote.objects.exists())
        url = reverse("order_note", args=["shed", self.shed.pk])
        self.assertEqual(self.client.post(url, {"check": "nope"}).status_code, 404)

    def test_the_same_gap_is_counted_once_per_use_and_returns_after_a_fix(self):
        self.go_ahead(reason="gap", gap="Angled  wall")
        gap = OrderGap.objects.get()
        edit = reverse("order_gap_edit", args=[gap.pk])
        self.client.force_login(self.manager())
        self.client.post(edit, {"title": "Angled wall", "link": "", "fixed": "on"})
        gap.refresh_from_db()
        self.assertIsNotNone(gap.fixed_at)
        self.option("SOW1827", "18x27 Window")
        self.go_ahead("placed", reason="gap", gap="angled WALL")
        gap.refresh_from_db()
        self.assertIsNone(gap.fixed_at)
        page = self.client.get(reverse("order_gaps"))
        self.assertEqual([g.uses for g in page.context["open_gaps"]], [2])

    def manager(self):
        self.user.is_staff = True
        self.user.save()
        return self.user

    def test_naming_an_entry_after_another_combines_them(self):
        self.go_ahead(reason="gap", gap="Angled wall")
        self.option("SOW1827", "18x27 Window")
        self.go_ahead("placed", reason="gap", gap="Wall at an angle")
        other = OrderGap.objects.get(title="Wall at an angle")
        url = reverse("order_gap_edit", args=[other.pk])
        self.assertEqual(self.client.post(url, {"title": "x"}).status_code, 403)
        self.client.force_login(self.manager())
        self.client.post(url, {"title": "ANGLED wall", "link": ""})
        self.assertEqual(OrderGap.objects.get().notes.count(), 2)

    def test_load_problems_can_be_noted_too(self):
        load = TruckLoad.objects.create(year=2026, load_number=7)
        Shed.objects.update(load=load)
        url = reverse("order_note", args=["load", load.pk])
        data = {"check": "pickup", "problem": "Not set.", "reason": "elsewhere"}
        data["note"] = "Hauler will call"
        self.assertEqual(self.client.post(url, data).status_code, 403)
        self.client.force_login(self.manager())
        self.client.post(url, data)
        page = self.client.get(reverse("load_order_readiness", args=[load.pk]))
        self.assertContains(page, "Hauler will call")

    def test_pages_survive_a_deleted_account(self):
        self.client.post(self.url, self.answers())
        self.go_ahead(reason="gap", gap="Angled wall")
        sheet = {"kind": "replace", "gap": "Angled wall", "file": upload(pdf("X"))}
        self.client.post(reverse("shed_sheets", args=[self.shed.pk]), sheet)
        OrderNote.objects.update(created_by=None)
        ShedSheet.objects.update(uploaded_by=None)
        self.shed.order_verifications.update(verified_by=None)
        gap = OrderGap.objects.get()
        for url in (
            self.url,
            reverse("order_readiness"),
            reverse("shed_sheets", args=[self.shed.pk]),
            reverse("order_gap_edit", args=[gap.pk]),
        ):
            self.assertContains(self.client.get(url), "ormer user")

    def test_outsiders_cannot_note_and_cannot_be_sent_elsewhere(self):
        response = self.go_ahead(next="https://example.com/")
        self.assertEqual(response.url, self.url)
        note = OrderNote.objects.get()
        self.client.logout()
        self.client.force_login(type(self.user).objects.create_user("outsider"))
        self.assertEqual(self.go_ahead().status_code, 403)
        undo = reverse("order_note_withdraw", args=[note.pk])
        self.assertEqual(self.client.post(undo).status_code, 403)
        self.assertNotContains(self.client.get(self.url), "Go ahead anyway")


class SheetTests(OrderBase):
    def setUp(self):
        super().setUp()
        self.page = reverse("shed_sheets", args=[self.shed.pk])
        self.print = reverse("filled_form", args=[self.shed.pk])

    def add(self, *pages, kind="replace", gap="Angled wall", **extra):
        data = {"kind": kind, "gap": gap, "file": upload(pdf(*pages)), **extra}
        return self.client.post(self.page, data)

    def test_own_sheet_is_what_every_link_prints(self):
        original = text_of(self.client.get(self.print))
        self.assertRedirects(self.add("DRAWN BY HAND"), self.page)
        self.assertIn("DRAWN BY HAND", text_of(self.client.get(self.print))[0])
        crosscut = text_of(self.client.get(self.print + "?version=crosscut"))
        self.assertEqual(crosscut, original)
        self.assertIn("uploaded by Pat Lee", self.check("buildsheet").detail)
        self.add("SECOND TRY")
        self.assertIn("SECOND TRY", text_of(self.client.get(self.print))[0])
        self.assertContains(self.client.get(self.page), "no longer used (1)")
        sheet = ShedSheet.objects.get(removed_at__isnull=True)
        self.client.post(reverse("shed_sheet_remove", args=[sheet.pk]))
        self.assertEqual(text_of(self.client.get(self.print)), original)
        self.assertEqual(ShedSheet.objects.count(), 2)
        self.assertEqual(OrderGap.objects.get().sheets.count(), 2)

    def test_extra_pages_follow_the_buildsheet(self):
        before = len(text_of(self.client.get(self.print)))
        self.add("DETAIL A", "DETAIL B", kind="extra", gap="")
        pages = text_of(self.client.get(self.print))
        self.assertEqual(len(pages), before + 2)
        self.assertIn("DETAIL B", pages[-1])
        self.assertIn("2 extra pages", self.check("buildsheet").detail)

    def test_a_changed_shed_asks_for_another_look_at_the_sheet(self):
        self.add("DRAWN BY HAND")
        self.assertEqual(self.check("buildsheet").state, "ready")
        for color in ("Blue", "Red"):
            Shed.objects.update(siding_color=color)
            check = self.check("buildsheet")
            self.assertTrue(check.open)
            self.client.post(
                reverse("order_note", args=["shed", self.shed.pk]),
                {
                    "check": "buildsheet",
                    "problem": check.detail,
                    "reason": "correct",
                    "note": "Color only",
                },
            )
            self.assertFalse(self.check("buildsheet").open)

    def test_replacing_needs_a_reason_and_store_access(self):
        self.assertContains(self.add("X", gap=""), "Say why", status_code=422)
        self.client.force_login(type(self.user).objects.create_user("outsider"))
        self.assertEqual(self.add("X").status_code, 403)
        self.assertFalse(ShedSheet.objects.exists())
        self.client.logout()
        self.assertEqual(self.client.get(self.page).status_code, 302)

    def test_a_phone_photo_becomes_a_small_letter_page(self):
        photo = BytesIO()
        Image.effect_noise((4000, 3000), 60).convert("RGB").save(photo, "JPEG")
        data, pages = read_sheet(upload(photo.getvalue(), "photo.jpg"))
        page = PdfReader(BytesIO(data)).pages[0]
        self.assertEqual((pages, page.mediabox.width), (1, 792))
        self.assertLess(len(data), 4 * 1024 * 1024)

    def test_drawings_saved_as_markup_are_kept_without_their_links(self):
        writer = PdfWriter(clone_from=BytesIO(pdf("PAGE")))
        mark = FreeText(text="MOVE DOOR 6 IN", rect=(50, 50, 200, 100))
        mark[NameObject("/A")] = DictionaryObject(
            {NameObject("/URI"): TextStringObject("https://example.com")}
        )
        writer.add_annotation(0, mark)
        writer.add_js("app.alert(1)")
        source = BytesIO()
        writer.write(source)
        data, _ = read_sheet(upload(source.getvalue()))
        page = PdfReader(BytesIO(data)).pages[0]
        kept = page["/Annots"][0].get_object()
        self.assertEqual(kept["/Contents"], "MOVE DOOR 6 IN")
        self.assertNotIn("/A", kept)
        self.assertNotIn(b"app.alert", data)

    def test_unreadable_files_are_refused_in_plain_words(self):
        locked = PdfWriter(clone_from=BytesIO(pdf("X")))
        locked.encrypt("secret")
        output = BytesIO()
        locked.write(output)
        for data, words in (
            (b"hello", "Choose a PDF"),
            (b"%PDF-1.4 broken", "could not be read"),
            (output.getvalue(), "locked"),
            (pdf(*"ABCDEFGHIJK"), "between 1 and 10"),
        ):
            with self.subTest(words), self.assertRaisesMessage(BadSheet, words):
                read_sheet(upload(data))

    def test_a_load_prints_as_one_pdf(self):
        load = TruckLoad.objects.create(year=2026, load_number=7)
        url = reverse("load_buildsheets_pdf", args=[load.pk])
        self.assertEqual(self.client.get(url).status_code, 302)
        Shed.objects.update(load=load)
        one = len(text_of(self.client.get(url)))
        Shed.objects.create(
            serial="ZZZ",
            width="8",
            length="8",
            style="AFram",
            status="toord",
            contained_in_shed=self.shed,
        )
        self.add("DRAWN BY HAND")
        pages = text_of(self.client.get(url))
        self.assertEqual(len(pages), one + 1)
        self.assertIn("DRAWN BY HAND", pages[0])
        self.assertContains(
            self.client.get(reverse("load_order_readiness", args=[load.pk])),
            "All buildsheets for this load",
        )

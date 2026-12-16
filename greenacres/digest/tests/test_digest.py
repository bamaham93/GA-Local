"""Store digest: sections, recipients and stores, the window, sending."""

from datetime import date, datetime, timedelta
from datetime import timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch

from digest import render
from digest.build import build_digest
from digest.models import DigestRecipient, WebsitePriceChange
from digest.price_log import price_changed, record_price_changes
from digest.tasks import digest_window, send_store_digest
from django.contrib.auth.models import Group, User
from django.core import mail
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from inventory.models import ExtraLoadItem, Shed, ShedStatusLog, TruckLoad
from inventory.set_tag_models import SetTagItem, SetTagSale
from leadtime.models import Manufacturer
from maintenance.jobs import APPROVED_JOBS
from stores.models import Store

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=dt_timezone.utc)  # a Monday
SENDER = {
    "configured": True,
    "from_email": "crosscut@greenacres.info",
    "smtp_username": "crosscut@greenacres.info",
    "smtp_password": "app-password",
}


def make_shed(store, serial, *, status="inv", customer_code="GAGA", load=None, **extra):
    shed = Shed.objects.create(
        serial=serial,
        width=extra.pop("width", "10"),
        length=extra.pop("length", "16"),
        style=extra.pop("style", "M"),
        siding_painted=True,
        siding_color="Whi",
        trim_color="Black",
        roofing_color="DBla",
        status="inv",
        customer_code=customer_code,
        store=store,
        load=load,
        **extra,
    )
    if status != "inv":
        Shed.objects.filter(pk=shed.pk).update(status=status)
        shed.refresh_from_db()
    return shed


def mark_sold(shed, when, sale_type=Shed.SaleType.STOCK):
    Shed.objects.filter(pk=shed.pk).update(status=Shed.Status.SOLD, sale_type=sale_type)
    log = ShedStatusLog.objects.create(
        shed=shed, old_status=Shed.Status.INVENTORY, new_status=Shed.Status.SOLD
    )
    ShedStatusLog.objects.filter(pk=log.pk).update(timestamp=when)


class DigestTestCase(TestCase):
    def setUp(self):
        self.marietta = self.store("Marietta", 35)
        self.easton = self.store("Easton", 0)
        self.recipient = DigestRecipient.objects.create(
            name="Jacob", email="jacob@example.com"
        )
        self.recipient.stores.set([self.marietta])

    @staticmethod
    def store(name, target):
        store = Store.objects.filter(name=name).first()
        if store is None:
            store = Store.objects.create(name=name, code=name.lower())
        Store.objects.filter(pk=store.pk).update(stock_shed_target=target, active=True)
        store.refresh_from_db()
        return store

    def build(self, recipient=None, start=None, end=NOW):
        return build_digest(
            recipient or self.recipient, start=start or NOW - timedelta(days=7), end=end
        )

    def store_section(self, digest, key, store=None):
        store = store or self.marietta
        for block in digest.store_blocks:
            if block.store == store:
                for section, data in block.sections:
                    if section.key == key:
                        return data
        return None

    def global_section(self, digest, key):
        for section, data in digest.global_sections:
            if section.key == key:
                return data
        return None


class BottomLineTests(DigestTestCase):
    def test_stock_target_and_gap_with_pipeline(self):
        for n in range(30):
            make_shed(self.marietta, f"M{n:03d}")
        make_shed(self.marietta, "P1", status="ordd")
        make_shed(self.marietta, "P2", status="toord")
        make_shed(self.marietta, "C1", status="ordd", customer_code="SMITH")
        make_shed(self.easton, "E1")

        data = self.store_section(self.build(), "bottom_line")

        self.assertEqual(data["in_stock"], 30)
        self.assertEqual(data["target"], 35)
        self.assertEqual(data["gap_text"], "5 below")
        self.assertEqual(data["stock_coming"], 2)
        self.assertEqual(data["after_pipeline_text"], "3 below target")

    def test_store_with_nothing_has_no_bottom_line(self):
        self.recipient.stores.set([self.easton])
        self.assertIsNone(self.store_section(self.build(), "bottom_line", self.easton))


class PipelineTests(DigestTestCase):
    def setUp(self):
        super().setUp()
        self.today = date(2026, 12, 21)
        self.soon = TruckLoad.objects.create(
            year=2026, load_number=12, pickup_date=self.today + timedelta(days=3)
        )
        self.later = TruckLoad.objects.create(
            year=2026, load_number=14, pickup_date=self.today + timedelta(days=20)
        )
        self.late = TruckLoad.objects.create(
            year=2026, load_number=9, pickup_date=self.today - timedelta(days=2)
        )
        self.planned = TruckLoad.objects.create(year=2027, load_number=1)
        self.received = TruckLoad.objects.create(
            year=2026,
            load_number=5,
            pickup_date=self.today - timedelta(days=30),
            received_date=self.today - timedelta(days=28),
        )
        self.mfg = Manufacturer.objects.create(name="Patio Maker", code="PM")

    def test_counts_order_and_contents(self):
        make_shed(self.marietta, "S1", status="ordd", load=self.later)
        make_shed(
            self.marietta,
            "S2",
            status="ordd",
            load=self.soon,
            width="12",
            length="20",
            style="DBarn",
        )
        make_shed(
            self.marietta, "S3", status="ordd", load=self.soon, customer_code="JONES"
        )
        make_shed(self.marietta, "S4", status="toord", load=self.planned)
        make_shed(self.marietta, "S5", status="toord")
        make_shed(self.marietta, "S6", status="ordd", load=self.late)
        make_shed(self.easton, "E1", status="ordd", load=self.soon)
        make_shed(self.marietta, "INV", status="inv", load=self.received)
        ExtraLoadItem.objects.create(
            name="PO 5512", store=self.marietta, load=self.soon, manufacturer=self.mfg
        )
        ExtraLoadItem.objects.create(
            name="PO 5513", store=self.marietta, load=self.planned
        )
        ExtraLoadItem.objects.create(  # received: not pipeline
            name="PO 5000",
            store=self.marietta,
            load=self.soon,
            received_quantity=Decimal("4"),
        )
        ExtraLoadItem.objects.create(  # on a received load
            name="PO 4000", store=self.marietta, load=self.received
        )
        ExtraLoadItem.objects.create(  # not furniture
            name="Shade kit",
            store=self.marietta,
            load=self.soon,
            category=ExtraLoadItem.Category.SHADE_COMPONENT,
        )

        data = self.store_section(self.build(), "pipeline")

        self.assertEqual(
            (
                data["stock_sheds"],
                data["customer_sheds"],
                data["total_sheds"],
                data["furniture_pos"],
            ),
            (5, 1, 6, 2),
        )
        self.assertEqual(
            [load["title"] for load in data["scheduled"]],
            ["2026 Load #9", "2026 Load #12", "2026 Load #14"],
        )
        self.assertTrue(data["scheduled"][0]["late"])
        self.assertFalse(data["scheduled"][1]["late"])
        soon = data["scheduled"][1]
        self.assertEqual(
            soon["sheds"][0],
            {"serial": "S2", "size": "12x20", "style": "Dutch Barn", "kind": "Stock"},
        )
        self.assertEqual(soon["sheds"][1]["kind"], "Customer")
        self.assertEqual(soon["furniture"], [{"po": "PO 5512", "mfg": "PM"}])
        self.assertEqual([load["title"] for load in data["planned"]], ["2027 Load #1"])
        self.assertEqual(
            data["planned"][0]["furniture"], [{"po": "PO 5513", "mfg": ""}]
        )
        self.assertEqual([row["serial"] for row in data["unassigned"]], ["S5"])

    def test_kit_inside_another_shed_uses_that_sheds_load(self):
        parent = make_shed(self.marietta, "PARENT", status="ordd", load=self.soon)
        make_shed(self.marietta, "KIT", status="ordd", contained_in_shed=parent)

        data = self.store_section(self.build(), "pipeline")

        self.assertEqual(data["unassigned"], [])
        self.assertEqual(
            [row["serial"] for row in data["scheduled"][0]["sheds"]],
            ["KIT", "PARENT"],
        )

    def test_store_without_pipeline_has_no_section(self):
        make_shed(self.marietta, "INV")
        self.assertIsNone(self.store_section(self.build(), "pipeline"))


class SoldTests(DigestTestCase):
    def test_sheds_sold_in_the_window_for_the_store(self):
        a = make_shed(self.marietta, "A1")
        b = make_shed(self.marietta, "B1", width="8", length="12", style="CC")
        old = make_shed(self.marietta, "OLD")
        other = make_shed(self.easton, "E1")
        back = make_shed(self.marietta, "BACK")
        mark_sold(a, NOW - timedelta(days=2))
        mark_sold(b, NOW - timedelta(days=1), Shed.SaleType.CUSTOMER_ORDER)
        mark_sold(old, NOW - timedelta(days=10))
        mark_sold(other, NOW - timedelta(days=1))
        mark_sold(back, NOW - timedelta(days=1))
        Shed.objects.filter(pk=back.pk).update(status=Shed.Status.INVENTORY)

        data = self.store_section(self.build(), "sheds_sold")

        self.assertEqual(
            (data["total"], data["stock"], data["customer_orders"]), (2, 1, 1)
        )
        self.assertEqual([row["serial"] for row in data["rows"]], ["A1", "B1"])
        self.assertEqual(data["rows"][1]["size"], "8x12")
        self.assertEqual(data["rows"][1]["style"], "Cape Cod")

    def test_set_tags_summarized_once_for_all_stores(self):
        chair = SetTagItem.objects.create(
            description="Rocker", item_number="R-1", quantity_available=3
        )
        table = SetTagItem.objects.create(description="Table", quantity_available=0)
        user = User.objects.create_user("seller")
        for item, qty, days in (
            (chair, 2, 1),
            (chair, 1, 2),
            (table, 1, 3),
            (table, 5, 12),
        ):
            sale = SetTagSale.objects.create(
                item=item, quantity=qty, remaining_quantity=0, sold_by=user
            )
            SetTagSale.objects.filter(pk=sale.pk).update(
                sold_at=NOW - timedelta(days=days)
            )

        data = self.global_section(self.build(), "set_tags_sold")

        self.assertEqual((data["pieces"], data["items"]), (4, 2))
        self.assertEqual(
            data["rows"][0], {"item": "R-1 — Rocker", "sold": 3, "left": 3}
        )
        self.assertEqual(data["rows"][1]["sold"], 1)


class PriceChangeTests(DigestTestCase):
    def test_first_price_is_not_a_change(self):
        self.assertFalse(price_changed(None, None, Decimal("100"), None))
        self.assertFalse(price_changed(Decimal("100.00"), None, "100", None))
        self.assertTrue(
            price_changed(Decimal("100"), None, Decimal("100"), Decimal("90"))
        )

    def test_shed_price_saving_records_changes(self):
        from webtools.listing_prices import save_shed_listing_prices

        shed = make_shed(self.marietta, "GA100")
        Shed.objects.filter(pk=shed.pk).update(website_regular_price=Decimal("5000"))
        save_shed_listing_prices(
            {
                "standard": [
                    {
                        "serial": "GA100",
                        "regular_price": Decimal("5000"),
                        "sale_price": Decimal("4500"),
                    }
                ]
            }
        )
        change = WebsitePriceChange.objects.get()
        self.assertEqual(change.kind, "shed")
        self.assertEqual(change.store, self.marietta)
        self.assertEqual(change.new_sale_price, Decimal("4500.00"))
        # Saving the same prices again is not a change.
        save_shed_listing_prices(
            {
                "standard": [
                    {
                        "serial": "GA100",
                        "regular_price": Decimal("5000"),
                        "sale_price": Decimal("4500"),
                    }
                ]
            }
        )
        self.assertEqual(WebsitePriceChange.objects.count(), 1)

    def test_one_line_per_store_and_for_set_tags(self):
        when = NOW - timedelta(days=1)
        record_price_changes(
            "shed",
            [
                {
                    "object_id": 1,
                    "label": "A",
                    "store_id": self.marietta.pk,
                    "old_regular": 100,
                    "old_sale": None,
                    "new_regular": 100,
                    "new_sale": 90,
                },
                {
                    "object_id": 2,
                    "label": "B",
                    "store_id": self.marietta.pk,
                    "old_regular": 100,
                    "old_sale": 80,
                    "new_regular": 100,
                    "new_sale": None,
                },
                {
                    "object_id": 3,
                    "label": "C",
                    "store_id": self.marietta.pk,
                    "old_regular": 100,
                    "old_sale": None,
                    "new_regular": 120,
                    "new_sale": None,
                },
                {
                    "object_id": 4,
                    "label": "D",
                    "store_id": self.easton.pk,
                    "old_regular": 100,
                    "old_sale": None,
                    "new_regular": 90,
                    "new_sale": None,
                },
            ],
            changed_at=when,
        )
        record_price_changes(
            "set_tag",
            [
                {
                    "object_id": 9,
                    "label": "Rocker",
                    "store_id": None,
                    "old_regular": 300,
                    "old_sale": None,
                    "new_regular": 250,
                    "new_sale": None,
                }
            ],
            changed_at=when,
        )

        data = self.global_section(self.build(), "price_changes")

        self.assertEqual(
            data["lines"],
            [
                "Marietta sheds: 1 went on sale, 1 came off sale, 1 raised.",
                "Set Tags: 1 lowered.",
            ],
        )


class MismatchTests(DigestTestCase):
    def test_uses_stored_listings_for_the_recipients_stores(self):
        make_shed(self.marietta, "GA1")  # listed
        make_shed(self.marietta, "GA2")  # in stock, not listed
        make_shed(self.easton, "GA3")  # other store, not listed
        sold = make_shed(self.marietta, "GA4")
        mark_sold(sold, NOW - timedelta(days=30))
        listings = {
            "standard": [{"serial": "GA1"}, {"serial": "GA4"}, {"serial": "ZZ9"}],
            "clearance": [],
        }
        with patch(
            "webtools.listings_cache.get_listings", return_value=(listings, NOW)
        ):
            data = self.global_section(self.build(), "website_mismatches")

        self.assertEqual(data["not_listed"], ["GA2"])
        self.assertEqual(data["listed_sold"], ["GA4"])
        self.assertEqual(data["unmatched"], 1)

    def test_sold_shed_listed_under_a_photo_serial(self):
        from webtools.models import SerialAlias

        sold = make_shed(self.marietta, "GA7")
        mark_sold(sold, NOW - timedelta(days=30))
        SerialAlias.objects.create(photo_serial="PHOTO7", actual_serial="GA7")
        listings = {"standard": [{"serial": "PHOTO7"}], "clearance": []}
        with patch(
            "webtools.listings_cache.get_listings", return_value=(listings, NOW)
        ):
            data = self.global_section(self.build(), "website_mismatches")

        self.assertEqual(data["listed_sold"], ["GA7"])
        self.assertEqual(data["unmatched"], 0)

    def test_left_out_without_a_stored_website_read(self):
        make_shed(self.marietta, "GA2")
        with patch("webtools.listings_cache.get_listings", return_value=(None, None)):
            self.assertIsNone(self.global_section(self.build(), "website_mismatches"))


class RecipientTests(DigestTestCase):
    def test_linked_user_gets_their_assigned_stores(self):
        user = User.objects.create_user("pa", email="pa@example.com")
        user.groups.add(
            Group.objects.create(name="Store: Easton"),
            Group.objects.create(name="Store: Marietta"),
        )
        recipient = DigestRecipient.objects.create(name="PA", user=user)
        self.assertEqual(recipient.address, "pa@example.com")
        self.assertEqual(
            [s.name for s in recipient.store_list()], ["Easton", "Marietta"]
        )
        # Stores picked on the entry take over from the user's assignment.
        recipient.stores.set([self.easton])
        self.assertEqual([s.name for s in recipient.store_list()], ["Easton"])

    def test_needs_an_address(self):
        with self.assertRaises(ValidationError):
            DigestRecipient(name="Nobody").full_clean()

    def test_each_store_gets_its_own_block_in_store_order(self):
        make_shed(self.marietta, "M1")
        Store.objects.filter(pk=self.easton.pk).update(stock_shed_target=10)
        self.recipient.stores.set([self.marietta, self.easton])
        digest = self.build()
        self.assertEqual(digest.store_names, ["Easton", "Marietta"])
        html = render.html(digest)
        self.assertIn('href="#store-%d"' % self.easton.pk, html)
        self.assertIn('id="store-%d-bottom_line"' % self.marietta.pk, html)
        self.assertIn("Marietta: Bottom line", html)
        self.assertIn("Easton: Bottom line", html)

    def test_only_picked_sections(self):
        make_shed(self.marietta, "M1")
        make_shed(self.marietta, "P1", status="ordd")
        self.recipient.sections = ["pipeline"]
        self.recipient.save()
        digest = self.build()
        self.assertIsNone(self.store_section(digest, "bottom_line"))
        self.assertIsNotNone(self.store_section(digest, "pipeline"))

    def test_nothing_to_show_is_empty(self):
        self.recipient.stores.set([self.easton])
        with patch("webtools.listings_cache.get_listings", return_value=(None, None)):
            self.assertTrue(self.build().is_empty)


class WindowTests(DigestTestCase):
    def test_first_digest_covers_one_period(self):
        self.assertEqual(
            digest_window(self.recipient, now=NOW), (NOW - timedelta(days=7), NOW)
        )

    def test_since_last_digest(self):
        self.recipient.last_sent_at = NOW - timedelta(days=9)
        self.assertEqual(
            digest_window(self.recipient, now=NOW)[0], NOW - timedelta(days=9)
        )

    def test_old_last_digest_falls_back_to_one_period(self):
        self.recipient.last_sent_at = NOW - timedelta(days=40)
        self.assertEqual(
            digest_window(self.recipient, now=NOW)[0], NOW - timedelta(days=7)
        )
        self.assertEqual(
            digest_window(self.recipient, now=NOW, period_days=30)[0],
            NOW - timedelta(days=40),
        )


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
@patch("accounts.services.resolve_operational_smtp_sender", return_value=SENDER)
@patch("webtools.listings_cache.get_listings", return_value=(None, None))
class SendTests(DigestTestCase):
    def test_job_is_approved(self, *_):
        self.assertTrue(APPROVED_JOBS["digest.tasks.send_store_digest"].sends_messages)
        self.assertTrue(
            APPROVED_JOBS["maintenance.tasks.email_db_backup"].sends_messages
        )

    def test_sends_html_with_text_and_records_last_sent(self, *_):
        make_shed(self.marietta, "M1")
        quiet = DigestRecipient.objects.create(name="Quiet", email="quiet@example.com")
        quiet.stores.set([self.easton])
        DigestRecipient.objects.create(
            name="Off", email="off@example.com", active=False
        )

        result = send_store_digest()

        self.assertEqual(result, "Sent 1; 1 had nothing to show.")
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ["jacob@example.com"])
        self.assertIn("Store digest: Marietta", message.subject)
        self.assertIn("Sheds in stock: 1", message.body)
        html, mimetype = message.alternatives[0]
        self.assertEqual(mimetype, "text/html")
        self.assertIn("Marietta: Bottom line", html)
        self.recipient.refresh_from_db()
        quiet.refresh_from_db()
        self.assertIsNotNone(self.recipient.last_sent_at)
        self.assertIsNone(quiet.last_sent_at)

    def test_a_failed_send_fails_the_run_after_trying_everyone(self, *_):
        make_shed(self.marietta, "M1")
        other = DigestRecipient.objects.create(name="Other", email="other@example.com")
        other.stores.set([self.marietta])
        with patch(
            "inventory.services.operational_email.send_mail",
            side_effect=[RuntimeError("refused"), 1],
        ):
            with self.assertRaisesMessage(
                RuntimeError, "Not sent to: jacob@example.com"
            ):
                send_store_digest()
        other.refresh_from_db()
        self.assertIsNotNone(other.last_sent_at)

    def test_without_smtp_sender_the_run_fails(self, _listings, sender):
        sender.return_value = {"configured": False}
        with self.assertRaisesMessage(RuntimeError, "global SMTP fallback"):
            send_store_digest()


class PreviewTests(DigestTestCase):
    def test_admin_preview_sends_nothing(self):
        admin = User.objects.create_superuser("boss", "boss@example.com", "pw")
        self.client.force_login(admin)
        make_shed(self.marietta, "M1")
        with patch("webtools.listings_cache.get_listings", return_value=(None, None)):
            response = self.client.get(
                reverse(
                    "admin:digest_digestrecipient_preview", args=[self.recipient.pk]
                )
            )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Marietta: Bottom line")
        self.assertEqual(len(mail.outbox), 0)

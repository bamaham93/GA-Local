from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from inventory.models import (
    ChecklistItemState,
    ChecklistTemplate,
    ChecklistTemplateItem,
    ChecklistVariant,
    Shed,
)

User = get_user_model()


class InvItem:
    def __init__(self, serial: str):
        self.serial = serial

    def __str__(self) -> str:
        return self.serial


class FakeQS(list):
    """
    A list subclass that mimics the parts of a Django QuerySet used by the
    webtools view: iteration and a zero-argument count() method.
    """

    def count(self):
        return len(self)


LOC_MEM_CACHE = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "webtools-tests",
    }
}


@override_settings(CACHES=LOC_MEM_CACHE)
class WebtoolsIndexViewTest(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(username="tester", password="pw")
        self.client.force_login(self.user)

    @patch("webtools.views.get_inventory")
    @patch("webtools.views.get_website_listings")
    def test_context_buckets_and_clearance_logic(self, mock_get_web, mock_get_inv):
        cache.clear()

        # Inventory list in DB (proper __str__ bound on the class)
        inv = FakeQS([InvItem("LS100001"), InvItem("LS100002")])
        mock_get_inv.return_value = inv

        # Website (standard + clearance)
        mock_get_web.return_value = {
            "standard": [
                {"serial": "LS100001", "title": "8x12 Cape Cod"},  # in both
                {"serial": "LS999999", "title": "10x16 Quaker"},  # web only
            ],
            "clearance": [
                {
                    "serial": "LS100002",
                    "title": "10x14 Shed",
                    "url": "u1",
                    "image": "i1",
                    "is_clearance": True,
                },  # match
                {
                    "serial": "LS222222",
                    "title": "8x10 Shed",
                    "url": "u2",
                    "image": "i2",
                    "is_clearance": True,
                },  # unmatched
            ],
        }

        resp = self.client.get(reverse("webtools_index"))
        self.assertEqual(resp.status_code, 200)

        ctx = resp.context
        self.assertEqual(
            [w["serial"] for w in ctx["web_only"]],
            ["LS999999", "LS222222"],
        )
        self.assertEqual([i.serial for i in ctx["inventory_only"]], [])
        self.assertEqual(
            [b["serial"] for b in ctx["inventory_and_web"]],
            ["LS100001", "LS100002"],
        )

        self.assertEqual([c["serial"] for c in ctx["clearance_matches"]], ["LS100002"])
        self.assertEqual(
            [c["serial"] for c in ctx["clearance_unmatched"]], ["LS222222"]
        )

        cached = cache.get("website_data")
        self.assertIsNotNone(cached)
        self.assertIn("standard", cached)
        self.assertIn("clearance", cached)

    @patch("webtools.views.get_inventory")
    @patch("webtools.views.get_website_listings")
    def test_duplicate_standard_and_clearance_match_counts_once(
        self, mock_get_web, mock_get_inv
    ):
        cache.clear()
        mock_get_inv.return_value = FakeQS([InvItem("LS100001")])
        mock_get_web.return_value = {
            "standard": [
                {"serial": "LS100001", "title": "8x12 Standard"},
            ],
            "clearance": [
                {
                    "serial": "LS100001",
                    "title": "8x12 Clearance",
                    "url": "u1",
                    "image": "i1",
                    "is_clearance": True,
                },
            ],
        }

        resp = self.client.get(reverse("webtools_index"))

        self.assertEqual(resp.status_code, 200)
        ctx = resp.context
        self.assertEqual([i.serial for i in ctx["inventory_only"]], [])
        self.assertEqual([b["serial"] for b in ctx["inventory_and_web"]], ["LS100001"])
        self.assertEqual([c["serial"] for c in ctx["clearance_matches"]], ["LS100001"])

    @patch("webtools.views.get_inventory")
    @patch("webtools.views.get_website_listings")
    def test_sold_in_cc_active_on_clearance_detected(
        self, mock_get_web, mock_get_inv
    ):
        cache.clear()
        sold_shed = Shed.objects.create(
            serial="LS777777",
            width=Shed.Width.W10,
            length=Shed.Length.L16,
            style=Shed.Style.MONTEREY,
            siding_painted=True,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.DUAL_BLACK,
            status=Shed.Status.SOLD,
        )
        mock_get_inv.return_value = FakeQS([])
        mock_get_web.return_value = {
            "standard": [],
            "clearance": [
                {
                    "serial": "LS777777",
                    "title": "Sold Clearance Shed",
                    "status": "Available",
                    "url": "u1",
                    "image": "i1",
                    "is_clearance": True,
                }
            ],
        }

        resp = self.client.get(reverse("webtools_index"))

        self.assertEqual(resp.status_code, 200)
        ctx = resp.context
        self.assertEqual([w["serial"] for w in ctx["web_only"]], [])
        self.assertEqual(
            [w["serial"] for w in ctx["sold_in_cc_active_on_web"]],
            ["LS777777"],
        )

        sold_shed.delete()

    @patch("webtools.views.get_inventory")
    @patch("webtools.views.get_website_listings")
    def test_sold_in_cc_and_sold_on_clearance_no_discrepancy(
        self, mock_get_web, mock_get_inv
    ):
        cache.clear()
        sold_shed = Shed.objects.create(
            serial="LS777778",
            width=Shed.Width.W10,
            length=Shed.Length.L16,
            style=Shed.Style.MONTEREY,
            siding_painted=True,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.DUAL_BLACK,
            status=Shed.Status.SOLD,
        )
        mock_get_inv.return_value = FakeQS([])
        mock_get_web.return_value = {
            "standard": [],
            "clearance": [
                {
                    "serial": "LS777778",
                    "title": "Sold Clearance Shed",
                    "status": "Sold",
                    "url": "u1",
                    "image": "i1",
                    "is_clearance": True,
                }
            ],
        }

        resp = self.client.get(reverse("webtools_index"))

        self.assertEqual(resp.status_code, 200)
        ctx = resp.context
        self.assertNotIn(
            "LS777778", [w["serial"] for w in ctx["sold_in_cc_active_on_web"]]
        )
        self.assertNotIn("LS777778", [w["serial"] for w in ctx["web_only"]])

        sold_shed.delete()

    @patch("webtools.views.get_inventory")
    @patch("webtools.views.get_website_listings")
    def test_uses_cached_website_data(self, mock_get_web, mock_get_inv):
        cache.clear()

        mock_get_inv.return_value = FakeQS([InvItem("LS100001")])

        cached_website_data = {
            "standard": [{"serial": "LSX"}],
            "clearance": [
                {
                    "serial": "LSY",
                    "title": "c",
                    "url": "u",
                    "image": "i",
                    "is_clearance": True,
                }
            ],
        }
        cache.set("website_data", cached_website_data, timeout=300)

        resp = self.client.get(reverse("webtools_index"))
        self.assertEqual(resp.status_code, 200)
        mock_get_web.assert_not_called()

    @patch("webtools.views.get_inventory")
    @patch("webtools.views.get_website_listings")
    def test_inventory_only_cards_show_photo_checklist_statuses(
        self, mock_get_web, mock_get_inv
    ):
        cache.clear()
        shed = Shed.objects.create(
            serial="LS300001",
            width=Shed.Width.W10,
            length=Shed.Length.L16,
            style=Shed.Style.MONTEREY,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.DUAL_BLACK,
            status=Shed.Status.INVENTORY,
            customer_code="GAGA",
        )
        template = ChecklistTemplate.objects.create(
            name="Stock Shed",
            target_type=ChecklistTemplate.TargetType.SHED,
            category_key=Shed.Style.MONTEREY,
            checklist_type=ChecklistVariant.STOCK_SHED,
        )
        take = ChecklistTemplateItem.objects.create(
            template=template, label="Photos - Take", sort_order=1
        )
        ChecklistTemplateItem.objects.create(
            template=template, label="Photos - Upload", sort_order=2
        )
        ChecklistItemState.objects.create(
            template_item=take,
            content_type=ContentType.objects.get_for_model(Shed),
            object_id=shed.id,
            is_completed=True,
        )

        mock_get_inv.return_value = FakeQS([shed])
        mock_get_web.return_value = {"standard": [], "clearance": []}

        resp = self.client.get(reverse("webtools_index"))

        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "1/2 done")
        self.assertContains(resp, "Photos - Take")
        self.assertContains(resp, "Photos - Upload")
        self.assertContains(resp, "Done")
        self.assertContains(resp, "Open")

    @patch("webtools.views.get_inventory")
    @patch("webtools.views.get_website_listings")
    def test_sold_sheds_excluded_from_web_only(self, mock_get_web, mock_get_inv):
        cache.clear()

        mock_get_inv.return_value = FakeQS([])
        mock_get_web.return_value = {
            "standard": [
                {"serial": "LS111111", "status": "Sold", "description": "8x12"},
                {"serial": "LS222222", "status": "Available", "description": "10x16"},
                {"serial": "LS333333", "status": "sold", "description": "12x20"},
            ],
            "clearance": [],
        }

        resp = self.client.get(reverse("webtools_index"))
        self.assertEqual(resp.status_code, 200)

        serials = [w["serial"] for w in resp.context["web_only"]]
        self.assertNotIn("LS111111", serials)
        self.assertNotIn("LS333333", serials)
        self.assertIn("LS222222", serials)

    @patch("webtools.views.get_inventory")
    @patch("webtools.views.get_website_listings")
    def test_sold_in_cc_active_on_web_detected(self, mock_get_web, mock_get_inv):
        """
        A shed that is SOLD in CrossCut but still active on the website
        should appear in sold_in_cc_active_on_web, not in web_only.
        """
        cache.clear()

        # Create a SOLD shed in the DB
        sold_shed = Shed.objects.create(
            serial="LS777777",
            width=Shed.Width.W10,
            length=Shed.Length.L16,
            style=Shed.Style.MONTEREY,
            siding_painted=True,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.DUAL_BLACK,
            status=Shed.Status.SOLD,
        )

        mock_get_inv.return_value = FakeQS([])
        mock_get_web.return_value = {
            "standard": [
                # Sold in CC, but website shows it as active (not sold)
                {
                    "serial": "LS777777",
                    "status": "Available",
                    "description": "10x16 Apex",
                },
                # Normal web-only shed
                {
                    "serial": "LS888888",
                    "status": "Available",
                    "description": "8x12 Apex",
                },
            ],
            "clearance": [],
        }

        resp = self.client.get(reverse("webtools_index"))
        self.assertEqual(resp.status_code, 200)

        ctx = resp.context
        cc_discrepancies = [w["serial"] for w in ctx["sold_in_cc_active_on_web"]]
        web_only_serials = [w["serial"] for w in ctx["web_only"]]

        # LS777777 is sold in CC and active on web → discrepancy
        self.assertIn("LS777777", cc_discrepancies)
        # LS777777 should NOT appear in the normal web_only list
        self.assertNotIn("LS777777", web_only_serials)
        # LS888888 is not sold in CC → stays in normal web_only
        self.assertIn("LS888888", web_only_serials)
        self.assertTrue(ctx["sold_in_cc_active_on_web"])
        discrepancy = ctx["sold_in_cc_active_on_web"][0]
        self.assertEqual(discrepancy["crosscut_status"], "Sold")
        self.assertEqual(discrepancy["website_status"], "Available")
        self.assertIn("LS777777", discrepancy["gmail_compose_url"])
        self.assertIn(
            "Shed+to+be+marked+sold+on+website", discrepancy["gmail_compose_url"]
        )
        self.assertContains(resp, "Draft Email")
        self.assertContains(resp, "badge rounded-pill bg-danger")

        sold_shed.delete()

    @patch("webtools.views.get_inventory")
    @patch("webtools.views.get_website_listings")
    def test_sold_on_web_active_in_cc_detected(self, mock_get_web, mock_get_inv):
        """
        A shed that is still INVENTORY in CrossCut but sold on the website
        should appear in sold_on_web_active_in_cc, not in inventory_and_web.
        """
        cache.clear()

        mock_get_inv.return_value = FakeQS([
            InvItem("LS100001"),  # matched, normal
            InvItem("LS200002"),  # matched, but website says sold
        ])
        mock_get_web.return_value = {
            "standard": [
                {
                    "serial": "LS100001",
                    "status": "Available",
                    "description": "8x12 Cape Cod",
                },
                # Website shows sold, but CrossCut still has it as inventory
                {"serial": "LS200002", "status": "Sold", "description": "10x16 Quaker"},
            ],
            "clearance": [],
        }

        resp = self.client.get(reverse("webtools_index"))
        self.assertEqual(resp.status_code, 200)

        ctx = resp.context
        web_discrepancies = [w["serial"] for w in ctx["sold_on_web_active_in_cc"]]
        inv_and_web_serials = [w["serial"] for w in ctx["inventory_and_web"]]

        # LS200002 is sold on web but active in CC → discrepancy
        self.assertIn("LS200002", web_discrepancies)
        # LS200002 should NOT appear in the normal inventory_and_web list
        self.assertNotIn("LS200002", inv_and_web_serials)
        # LS100001 is normal match → stays in inventory_and_web
        self.assertIn("LS100001", inv_and_web_serials)
        self.assertTrue(ctx["sold_on_web_active_in_cc"])
        discrepancy = ctx["sold_on_web_active_in_cc"][0]
        self.assertEqual(discrepancy["crosscut_status"], "Inventory")
        self.assertEqual(discrepancy["website_status"], "Sold")
        self.assertIn("LS200002", discrepancy["gmail_compose_url"])
        self.assertIn(
            "Shed+to+be+marked+sold+in+CrossCut", discrepancy["gmail_compose_url"]
        )
        self.assertContains(resp, "badge rounded-pill bg-success")

    @patch("webtools.views.get_inventory")
    @patch("webtools.views.get_website_listings")
    def test_sold_in_cc_and_sold_on_web_no_discrepancy(
        self, mock_get_web, mock_get_inv
    ):
        """
        A shed sold in both CrossCut AND the website is not a discrepancy
        and should not appear in either discrepancy list.
        """
        cache.clear()

        sold_shed = Shed.objects.create(
            serial="LS999000",
            width=Shed.Width.W10,
            length=Shed.Length.L16,
            style=Shed.Style.MONTEREY,
            siding_painted=True,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.DUAL_BLACK,
            status=Shed.Status.SOLD,
        )

        mock_get_inv.return_value = FakeQS([])
        mock_get_web.return_value = {
            "standard": [
                # Sold on both sides → no discrepancy
                {"serial": "LS999000", "status": "Sold", "description": "10x16 Apex"},
            ],
            "clearance": [],
        }

        resp = self.client.get(reverse("webtools_index"))
        self.assertEqual(resp.status_code, 200)

        ctx = resp.context
        self.assertNotIn(
            "LS999000", [w["serial"] for w in ctx["sold_in_cc_active_on_web"]]
        )
        self.assertNotIn(
            "LS999000", [w["serial"] for w in ctx["sold_on_web_active_in_cc"]]
        )
        self.assertNotIn("LS999000", [w["serial"] for w in ctx["web_only"]])

        sold_shed.delete()


class InventoryCountMismatchAlertTest(TestCase):
    """
    Unit tests for _check_inventory_count.

    Call the helper directly so setup stays simple and the tests are not
    coupled to the full view pipeline.
    """

    def _call(self, inventory_only, inventory_and_web, sold_on_web, cc_total):
        from webtools.views import _check_inventory_count

        _check_inventory_count(inventory_only, inventory_and_web, sold_on_web, cc_total)

    def test_mismatch_creates_notification(self):
        """
        When the categorised count differs from cc_total, a warning notification
        with category 'webtools_count_mismatch' is created.
        """
        from notifications.models import Notification

        Notification.objects.filter(category="webtools_count_mismatch").delete()

        # 2 items categorised, but cc_total claims 5 → mismatch
        self._call(
            inventory_only=[InvItem("LS100001")],
            inventory_and_web=[{"serial": "LS100002"}],
            sold_on_web=[],
            cc_total=5,
        )

        notif = Notification.objects.filter(
            category="webtools_count_mismatch", dismissed=False
        ).first()
        self.assertIsNotNone(notif)
        self.assertEqual(notif.severity, Notification.Severity.WARNING)
        self.assertIn("5", notif.message)

    def test_no_duplicate_notification_on_repeated_call(self):
        """
        Calling the check again while a mismatch notification already exists
        must not create a second notification.
        """
        from notifications.models import Notification

        Notification.objects.filter(category="webtools_count_mismatch").delete()

        # First call — creates one notification
        self._call([], [], [], cc_total=99)
        count_after_first = Notification.objects.filter(
            category="webtools_count_mismatch", dismissed=False
        ).count()
        self.assertEqual(count_after_first, 1)

        # Second call — should not create a duplicate
        self._call([], [], [], cc_total=99)
        count_after_second = Notification.objects.filter(
            category="webtools_count_mismatch", dismissed=False
        ).count()
        self.assertEqual(count_after_second, 1)

    def test_matching_counts_dismiss_existing_notification(self):
        """
        When counts agree, any stale mismatch notification is dismissed.
        """
        from notifications.models import Notification
        from notifications.services import NotificationService

        Notification.objects.filter(category="webtools_count_mismatch").delete()

        # Pre-create a stale mismatch notification
        NotificationService.create(
            message="stale mismatch",
            severity=Notification.Severity.WARNING,
            category="webtools_count_mismatch",
        )
        self.assertEqual(
            Notification.objects.filter(
                category="webtools_count_mismatch", dismissed=False
            ).count(),
            1,
        )

        # counts agree (2 == 2) → stale notification is dismissed
        self._call(
            inventory_only=[InvItem("LS100001")],
            inventory_and_web=[{"serial": "LS100002"}],
            sold_on_web=[],
            cc_total=2,
        )

        remaining = Notification.objects.filter(
            category="webtools_count_mismatch", dismissed=False
        ).count()
        self.assertEqual(remaining, 0)

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse

User = get_user_model()


class InvItem:
    def __init__(self, serial: str):
        self.serial = serial

    def __str__(self) -> str:
        return self.serial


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
        inv = [InvItem("LS100001"), InvItem("LS100002")]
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
        self.assertEqual([w["serial"] for w in ctx["web_only"]], ["LS999999"])
        self.assertEqual([i.serial for i in ctx["inventory_only"]], ["LS100002"])
        self.assertEqual([b["serial"] for b in ctx["inventory_and_web"]], ["LS100001"])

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
    def test_uses_cached_website_data(self, mock_get_web, mock_get_inv):
        cache.clear()

        mock_get_inv.return_value = [InvItem("LS100001")]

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
    def test_sold_sheds_excluded_from_web_only(self, mock_get_web, mock_get_inv):
        cache.clear()

        mock_get_inv.return_value = []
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

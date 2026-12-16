# webtools/tests/test_website_url_saving.py
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.template.response import TemplateResponse
from django.test import RequestFactory, TestCase, override_settings
from inventory.models import Shed
from webtools import views

User = get_user_model()

TEST_CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "website-url-tests",
    }
}


def _render_stub(request, template_name, context):
    return TemplateResponse(request, template_name, context)


def _make_shed(**overrides):
    defaults = dict(
        serial="LS100001",
        customer_code="GAGA",
        width=Shed.Width.W10,
        length=Shed.Length.L16,
        style=Shed.Style.MONTEREY,
        siding_painted=True,
        siding_color=Shed.Color.WHITE,
        trim_color=Shed.Color.BLACK,
        roofing_color=Shed.RoofingColor.DUAL_BLACK,
        status=Shed.Status.INVENTORY,
    )
    defaults.update(overrides)
    return Shed.objects.create(**defaults)


@override_settings(CACHES=TEST_CACHES)
class SaveWebsiteUrlTests(TestCase):
    """
    Tests that the webtools view saves the website URL onto matched inventory sheds.
    """

    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(username="tester", password="pw")
        self.rf = RequestFactory()

    @patch("webtools.views.get_inventory")
    @patch("webtools.views.get_website_listings")
    @patch("webtools.views.render", side_effect=_render_stub)
    def test_website_url_saved_for_standard_match(
        self, _render, mock_listings, mock_inventory
    ):
        shed = _make_shed(serial="LS100001")
        mock_listings.return_value = {
            "standard": [
                {
                    "serial": "LS100001",
                    "img_link": "https://example.com/img.jpg",
                    "description": "10x16 Shed",
                    "url": "https://example.com/shed/ls100001/",
                }
            ],
            "clearance": [],
        }
        mock_inventory.return_value = [shed]

        req = self.rf.get("/webtools/")
        req.user = self.user
        views.webtools_index(req)

        shed.refresh_from_db()
        self.assertEqual(shed.website_url, "https://example.com/shed/ls100001/")
        self.assertEqual(shed.website_image_url, "https://example.com/img.jpg")

    @patch("webtools.views.get_inventory")
    @patch("webtools.views.get_website_listings")
    @patch("webtools.views.render", side_effect=_render_stub)
    def test_website_url_saved_for_clearance_match(
        self, _render, mock_listings, mock_inventory
    ):
        shed = _make_shed(serial="LS200001")
        mock_listings.return_value = {
            "standard": [],
            "clearance": [
                {
                    "serial": "LS200001",
                    "title": "10x16 Clearance Shed",
                    "url": "https://example.com/clearance/ls200001/",
                    "image": "https://example.com/clearance.jpg",
                    "is_clearance": True,
                }
            ],
        }
        mock_inventory.return_value = [shed]

        req = self.rf.get("/webtools/")
        req.user = self.user
        views.webtools_index(req)

        shed.refresh_from_db()
        self.assertEqual(shed.website_url, "https://example.com/clearance/ls200001/")
        self.assertEqual(shed.website_image_url, "https://example.com/clearance.jpg")

    @patch("webtools.views.get_inventory")
    @patch("webtools.views.get_website_listings")
    @patch("webtools.views.render", side_effect=_render_stub)
    def test_website_url_not_saved_when_no_url_in_web_item(
        self, _render, mock_listings, mock_inventory
    ):
        shed = _make_shed(serial="LS300001")
        mock_listings.return_value = {
            "standard": [
                {
                    "serial": "LS300001",
                    "img_link": "https://example.com/img.jpg",
                    "description": "10x16 Shed",
                    # no 'url' key
                }
            ],
            "clearance": [],
        }
        mock_inventory.return_value = [shed]

        req = self.rf.get("/webtools/")
        req.user = self.user
        views.webtools_index(req)

        shed.refresh_from_db()
        self.assertIsNone(shed.website_url)
        self.assertEqual(shed.website_image_url, "https://example.com/img.jpg")

    @patch("webtools.views.get_inventory")
    @patch("webtools.views.get_website_listings")
    @patch("webtools.views.render", side_effect=_render_stub)
    def test_website_url_not_saved_for_inventory_only_shed(
        self, _render, mock_listings, mock_inventory
    ):
        shed = _make_shed(serial="LS400001")
        mock_listings.return_value = {
            "standard": [
                {
                    "serial": "LS999999",
                    "url": "https://example.com/shed/ls999999/",
                }
            ],
            "clearance": [],
        }
        mock_inventory.return_value = [shed]

        req = self.rf.get("/webtools/")
        req.user = self.user
        views.webtools_index(req)

        shed.refresh_from_db()
        self.assertIsNone(shed.website_url)
        self.assertIsNone(shed.website_image_url)


@override_settings(CACHES=TEST_CACHES)
class SaveWebsitePriceFromWebsiteToolsTests(TestCase):
    """Opening Website Tools saves the prices it scraped, for mid-day price changes."""

    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(username="pricer", password="pw")
        self.rf = RequestFactory()

    @patch("webtools.views.get_inventory")
    @patch("webtools.views.get_website_listings")
    @patch("webtools.views.render", side_effect=_render_stub)
    def test_website_tools_saves_prices(self, _render, mock_listings, mock_inventory):
        from decimal import Decimal

        shed = _make_shed(serial="LS500001")
        mock_listings.return_value = {
            "standard": [
                {
                    "serial": "LS500001",
                    "url": "https://example.com/shed/ls500001/",
                    "regular_price": Decimal("6795.00"),
                    "sale_price": Decimal("5096.25"),
                }
            ],
            "clearance": [],
        }
        mock_inventory.return_value = [shed]

        req = self.rf.get("/webtools/")
        req.user = self.user
        views.webtools_index(req)

        shed.refresh_from_db()
        self.assertEqual(shed.website_regular_price, Decimal("6795.00"))
        self.assertEqual(shed.website_sale_price, Decimal("5096.25"))

    @patch("webtools.views.save_shed_listing_prices", side_effect=RuntimeError("boom"))
    @patch("webtools.views.get_inventory")
    @patch("webtools.views.get_website_listings")
    @patch("webtools.views.render", side_effect=_render_stub)
    def test_price_failure_does_not_break_the_page(
        self, _render, mock_listings, mock_inventory, _save
    ):
        shed = _make_shed(serial="LS500002")
        mock_listings.return_value = {"standard": [], "clearance": []}
        mock_inventory.return_value = [shed]

        req = self.rf.get("/webtools/")
        req.user = self.user
        response = views.webtools_index(req)

        self.assertEqual(response.status_code, 200)

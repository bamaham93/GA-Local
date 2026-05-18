# webtools/tests/test_website_url_saving.py
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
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


class EmailContainsWebsiteUrlTests(TestCase):
    """
    Tests that the sold shed email includes the website URL when available.
    """

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="tester2", password="x")

    def _make_shed(self, **overrides):
        defaults = dict(
            serial="INV001",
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

    def test_email_contains_website_url_when_set(self):
        """
        When a shed with a website_url is sold, the email includes a link to it.
        """
        shed = self._make_shed(
            serial="INV002",
            website_url="https://www.greenacresoutdoor.com/sheds/inv002/",
        )
        mail.outbox = []

        shed.status = Shed.Status.SOLD
        shed._status_changed_by = self.user
        shed.save()

        self.assertEqual(len(mail.outbox), 1)
        html_content = mail.outbox[0].alternatives[0][0]
        self.assertIn("https://www.greenacresoutdoor.com/sheds/inv002/", html_content)
        self.assertIn("Website Listing", html_content)

    def test_email_contains_website_thumbnail_when_set(self):
        shed = self._make_shed(
            serial="INV004",
            website_image_url="https://www.greenacresoutdoor.com/images/inv004.jpg",
        )
        mail.outbox = []

        shed.status = Shed.Status.SOLD
        shed._status_changed_by = self.user
        shed.save()

        self.assertEqual(len(mail.outbox), 1)
        html_content = mail.outbox[0].alternatives[0][0]
        self.assertIn(
            "https://www.greenacresoutdoor.com/images/inv004.jpg", html_content
        )
        self.assertIn('alt="INV004 thumbnail"', html_content)

    def test_email_excludes_website_url_section_when_not_set(self):
        """
        When a shed has no website_url, the email does not include the website section.
        """
        shed = self._make_shed(serial="INV003", website_url=None)
        mail.outbox = []

        shed.status = Shed.Status.SOLD
        shed._status_changed_by = self.user
        shed.save()

        self.assertEqual(len(mail.outbox), 1)
        html_content = mail.outbox[0].alternatives[0][0]
        self.assertNotIn("Website Listing", html_content)
        self.assertNotIn('alt="INV003 thumbnail"', html_content)

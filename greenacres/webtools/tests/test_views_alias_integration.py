from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.template.response import TemplateResponse
from django.test import RequestFactory, TestCase, override_settings
from pypdf import PdfReader
from webtools import views
from webtools.models import SerialAlias

TEST_CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "serial-alias-tests",
    }
}


def _render_stub(request, template_name, context):
    # Return a TemplateResponse so we can read context without executing real templates
    return TemplateResponse(request, template_name, context)


def _extract_pdf_text(response):
    reader = PdfReader(BytesIO(response.content))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


@override_settings(CACHES=TEST_CACHES, DEBUG=True)
class WebtoolsAliasIntegrationTests(TestCase):
    def setUp(self):
        cache.clear()
        User = get_user_model()
        self.user = User.objects.create_user(
            username="tester", password="secret", is_staff=True, is_active=True
        )
        self.rf = RequestFactory()
        SerialAlias.objects.create(
            photo_serial="W123", actual_serial="LS123", active=True
        )

    @patch("webtools.views.get_inventory")
    @patch("webtools.views.get_website_listings")
    @patch("webtools.views.render", side_effect=_render_stub)
    def test_alias_promotes_card_into_inventory_and_web(
        self, _render, mock_listings, mock_inventory
    ):
        mock_listings.return_value = {
            "standard": [
                {"serial": "W123", "img_link": "x", "description": "Alias Test"}
            ],
            "clearance": [],
        }
        mock_inventory.return_value = [SimpleNamespace(serial="LS123")]

        req = self.rf.get("/webtools/")
        req.user = self.user  # satisfies @login_required

        resp = views.webtools_index(req)
        assert isinstance(resp, TemplateResponse)
        resp.render()
        ctx = resp.context_data

        inv_web = list(ctx["inventory_and_web"])
        web_only = list(ctx["web_only"])
        inv_only = list(ctx["inventory_only"])

        assert len(inv_web) == 1
        assert inv_web[0]["photo_serial"] == "W123"
        assert inv_web[0]["resolved_serial"] == "LS123"
        assert web_only == []
        assert inv_only == []

    @patch("webtools.views.get_inventory")
    @patch("webtools.views.get_website_listings")
    @patch("webtools.views.render", side_effect=_render_stub)
    def test_clearance_alias_is_not_inventory_only(
        self, _render, mock_listings, mock_inventory
    ):
        mock_listings.return_value = {
            "standard": [],
            "clearance": [
                {
                    "serial": "W123",
                    "title": "Alias Clearance Test",
                    "url": "https://example.com/clearance/w123/",
                    "image": "https://example.com/w123.jpg",
                    "is_clearance": True,
                }
            ],
        }
        mock_inventory.return_value = [SimpleNamespace(serial="LS123")]

        req = self.rf.get("/webtools/")
        req.user = self.user

        resp = views.webtools_index(req)
        assert isinstance(resp, TemplateResponse)
        resp.render()
        ctx = resp.context_data

        assert list(ctx["inventory_only"]) == []
        assert list(ctx["clearance_unmatched"]) == []
        inv_web = list(ctx["inventory_and_web"])
        assert len(inv_web) == 1
        assert inv_web[0]["photo_serial"] == "W123"
        assert inv_web[0]["resolved_serial"] == "LS123"
        clearance_matches = list(ctx["clearance_matches"])
        assert len(clearance_matches) == 1
        assert clearance_matches[0]["photo_serial"] == "W123"
        assert clearance_matches[0]["resolved_serial"] == "LS123"

    @patch("webtools.views.get_inventory")
    @patch("webtools.views.get_website_listings")
    @patch("webtools.views.render", side_effect=_render_stub)
    def test_alias_matching_normalizes_case_and_whitespace(
        self, _render, mock_listings, mock_inventory
    ):
        SerialAlias.objects.all().delete()
        SerialAlias.objects.create(
            photo_serial=" cc-ls254287 ",
            actual_serial=" ls254287 ",
            active=True,
        )
        mock_listings.return_value = {
            "standard": [
                {
                    "serial": "CC-LS254287",
                    "img_link": "x",
                    "description": "Alias Test",
                }
            ],
            "clearance": [],
        }
        mock_inventory.return_value = [SimpleNamespace(serial="LS254287")]

        req = self.rf.get("/webtools/")
        req.user = self.user

        resp = views.webtools_index(req)
        assert isinstance(resp, TemplateResponse)
        resp.render()
        ctx = resp.context_data

        assert list(ctx["web_only"]) == []
        assert list(ctx["inventory_only"]) == []
        inv_web = list(ctx["inventory_and_web"])
        assert len(inv_web) == 1
        assert inv_web[0]["photo_serial"] == "CC-LS254287"
        assert inv_web[0]["resolved_serial"] == "LS254287"

    @patch("webtools.views.get_inventory")
    @patch("webtools.views.get_website_listings")
    @patch("webtools.views.render", side_effect=_render_stub)
    def test_exact_inventory_serial_takes_precedence_over_alias(
        self, _render, mock_listings, mock_inventory
    ):
        SerialAlias.objects.all().delete()
        SerialAlias.objects.create(
            photo_serial="LS254287",
            actual_serial="LS254187",
            active=True,
        )
        mock_listings.return_value = {
            "standard": [
                {
                    "serial": "LS254287",
                    "img_link": "x",
                    "description": "Exact Serial Test",
                }
            ],
            "clearance": [],
        }
        mock_inventory.return_value = [
            SimpleNamespace(serial="LS254287"),
            SimpleNamespace(serial="LS254187"),
        ]

        req = self.rf.get("/webtools/")
        req.user = self.user

        resp = views.webtools_index(req)
        assert isinstance(resp, TemplateResponse)
        resp.render()
        ctx = resp.context_data

        inv_web = list(ctx["inventory_and_web"])
        inv_only = list(ctx["inventory_only"])

        assert list(ctx["web_only"]) == []
        assert len(inv_web) == 1
        assert inv_web[0]["serial"] == "LS254287"
        assert "resolved_serial" not in inv_web[0]
        assert [shed.serial for shed in inv_only] == ["LS254187"]

    @patch("webtools.views.get_inventory")
    @patch("webtools.views.get_website_listings")
    @patch("webtools.views.render", side_effect=_render_stub)
    def test_clearance_alias_matching_normalizes_case_and_whitespace(
        self, _render, mock_listings, mock_inventory
    ):
        SerialAlias.objects.all().delete()
        SerialAlias.objects.create(
            photo_serial=" cc-ls254287 ",
            actual_serial=" ls254287 ",
            active=True,
        )
        mock_listings.return_value = {
            "standard": [],
            "clearance": [
                {
                    "serial": "CC-LS254287",
                    "title": "Alias Clearance Test",
                    "url": "https://example.com/clearance/cc-ls254287/",
                    "image": "https://example.com/cc-ls254287.jpg",
                    "is_clearance": True,
                }
            ],
        }
        mock_inventory.return_value = [SimpleNamespace(serial="LS254287")]

        req = self.rf.get("/webtools/")
        req.user = self.user

        resp = views.webtools_index(req)
        assert isinstance(resp, TemplateResponse)
        resp.render()
        ctx = resp.context_data

        assert list(ctx["web_only"]) == []
        assert list(ctx["inventory_only"]) == []
        assert list(ctx["clearance_unmatched"]) == []
        inv_web = list(ctx["inventory_and_web"])
        assert len(inv_web) == 1
        assert inv_web[0]["photo_serial"] == "CC-LS254287"
        assert inv_web[0]["resolved_serial"] == "LS254287"

    @patch("webtools.views.get_inventory")
    @patch("webtools.views.get_website_listings")
    @patch("webtools.views.render", side_effect=_render_stub)
    def test_clearance_exact_inventory_serial_takes_precedence_over_alias(
        self, _render, mock_listings, mock_inventory
    ):
        SerialAlias.objects.all().delete()
        SerialAlias.objects.create(
            photo_serial="LS254287",
            actual_serial="LS254187",
            active=True,
        )
        mock_listings.return_value = {
            "standard": [],
            "clearance": [
                {
                    "serial": "LS254287",
                    "title": "Exact Clearance Serial Test",
                    "url": "https://example.com/clearance/ls254287/",
                    "image": "https://example.com/ls254287.jpg",
                    "is_clearance": True,
                }
            ],
        }
        mock_inventory.return_value = [
            SimpleNamespace(serial="LS254287"),
            SimpleNamespace(serial="LS254187"),
        ]

        req = self.rf.get("/webtools/")
        req.user = self.user

        resp = views.webtools_index(req)
        assert isinstance(resp, TemplateResponse)
        resp.render()
        ctx = resp.context_data

        inv_web = list(ctx["inventory_and_web"])
        inv_only = list(ctx["inventory_only"])

        assert list(ctx["web_only"]) == []
        assert list(ctx["clearance_unmatched"]) == []
        assert len(inv_web) == 1
        assert inv_web[0]["serial"] == "LS254287"
        assert "resolved_serial" not in inv_web[0]
        assert [shed.serial for shed in inv_only] == ["LS254187"]

    @patch("webtools.views.get_inventory")
    @patch("webtools.views.get_website_listings")
    def test_pdf_includes_clearance_alias_in_matched_section(
        self, mock_listings, mock_inventory
    ):
        mock_listings.return_value = {
            "standard": [],
            "clearance": [
                {
                    "serial": "W123",
                    "title": "Alias Clearance Test",
                    "url": "https://example.com/clearance/w123/",
                    "image": "https://example.com/w123.jpg",
                    "is_clearance": True,
                }
            ],
        }
        mock_inventory.return_value = [SimpleNamespace(serial="LS123")]

        req = self.rf.get("/webtools/comparison.pdf")
        req.user = self.user

        resp = views.webtools_comparison_pdf(req)

        assert resp.status_code == 200
        text = _extract_pdf_text(resp)
        assert "Inventory Only (0)" in text
        assert "Web & Inventory (1)" in text
        assert "LS123" in text
        assert "Alias Clearance Test" in text

    @patch("webtools.views.get_inventory")
    @patch("webtools.views.get_website_listings")
    def test_pdf_includes_unmatched_clearance_as_web_only(
        self, mock_listings, mock_inventory
    ):
        mock_listings.return_value = {
            "standard": [],
            "clearance": [
                {
                    "serial": "W999",
                    "title": "Clearance Only Test",
                    "url": "https://example.com/clearance/w999/",
                    "image": "https://example.com/w999.jpg",
                    "is_clearance": True,
                }
            ],
        }
        mock_inventory.return_value = []

        req = self.rf.get("/webtools/comparison.pdf")
        req.user = self.user

        resp = views.webtools_comparison_pdf(req)

        assert resp.status_code == 200
        text = _extract_pdf_text(resp)
        assert "Web Only (1)" in text
        assert "W999" in text
        assert "Clearance Only Test" in text

    @patch("webtools.views.get_inventory")
    @patch("webtools.views.get_website_listings")
    @patch("webtools.views.render", side_effect=_render_stub)
    def test_without_alias_it_stays_separate(
        self, _render, mock_listings, mock_inventory
    ):
        SerialAlias.objects.all().update(active=False)
        mock_listings.return_value = {
            "standard": [{"serial": "W123"}],
            "clearance": [],
        }
        mock_inventory.return_value = [SimpleNamespace(serial="LS123")]

        req = self.rf.get("/webtools/")
        req.user = self.user

        resp = views.webtools_index(req)
        assert isinstance(resp, TemplateResponse)
        resp.render()
        ctx = resp.context_data

        inv_web = list(ctx["inventory_and_web"])
        web_only = list(ctx["web_only"])
        inv_only = list(ctx["inventory_only"])

        assert inv_web == []
        assert len(web_only) == 1 and web_only[0]["serial"] == "W123"
        assert len(inv_only) == 1 and getattr(inv_only[0], "serial") == "LS123"

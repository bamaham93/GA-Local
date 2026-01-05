# file: webtools/tests/test_view_cache.py
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.template.response import TemplateResponse
from django.test import RequestFactory, TestCase, override_settings
from webtools import views

TEST_CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "webtools-view-cache",
    }
}


def _render_stub(request, template_name, context):
    return TemplateResponse(request, template_name, context)


@override_settings(CACHES=TEST_CACHES)
class WebtoolsViewCacheTests(TestCase):
    def setUp(self):
        cache.clear()
        User = get_user_model()
        self.user = User.objects.create_user("tester", password="secret")
        self.rf = RequestFactory()

    @patch("webtools.views.render", side_effect=_render_stub)
    @patch("webtools.views.get_inventory", return_value=[])
    @patch(
        "webtools.views.get_website_listings",
        return_value={"standard": [], "clearance": []},
    )
    def test_webtools_index_respects_cache(self, get_listings, get_inv, _render):
        # 1st request fills the cache
        req1 = self.rf.get("/webtools/")
        req1.user = self.user
        views.webtools_index(req1)

        # 2nd request should NOT call get_website_listings again
        with patch("webtools.views.get_website_listings") as spy:
            req2 = self.rf.get("/webtools/")
            req2.user = self.user
            views.webtools_index(req2)
            spy.assert_not_called()

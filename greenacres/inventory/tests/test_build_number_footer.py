from django.template.loader import render_to_string
from django.test import RequestFactory, TestCase, override_settings


class BuildNumberFooterTests(TestCase):
    def setUp(self):
        self.request_factory = RequestFactory()

    @override_settings(BUILD_NUMBER="1234")
    def test_base_template_renders_build_number(self):
        request = self.request_factory.get("/")
        html = render_to_string("base.html", {"title": "Test"}, request=request)

        self.assertIn("Build 1234", html)

from pathlib import Path

from django.contrib import messages
from django.contrib.messages.storage.fallback import FallbackStorage
from django.contrib.staticfiles import finders
from django.template.loader import render_to_string
from django.test import RequestFactory, TestCase


class UIAnimationTests(TestCase):
    def setUp(self):
        self.request_factory = RequestFactory()

    def test_base_template_loads_animation_assets(self):
        request = self.request_factory.get("/")
        html = render_to_string("base.html", {"title": "Test"}, request=request)

        self.assertIn("css/animate.min.css", html)
        self.assertIn("js/highlight.js", html)

    def test_animation_assets_are_available_as_static_files(self):
        self.assertIsNotNone(finders.find("css/animate.min.css"))
        self.assertIsNotNone(finders.find("js/highlight.js"))

    def test_highlight_helper_replaces_an_active_animation(self):
        helper_path = Path(finders.find("js/highlight.js"))
        helper = helper_path.read_text(encoding="utf-8")

        self.assertIn("new WeakMap()", helper)
        self.assertIn("clearAnimation(element);", helper)
        self.assertIn("removeEventListener('animationend', activeAnimation.cleanup)", helper)

    def test_messages_are_animated_on_render(self):
        request = self.request_factory.get("/")
        setattr(request, "session", self.client.session)
        storage = FallbackStorage(request)
        setattr(request, "_messages", storage)
        messages.success(request, "Saved")

        html = render_to_string("base.html", {"title": "Test"}, request=request)

        self.assertIn("animate__fadeInDown", html)

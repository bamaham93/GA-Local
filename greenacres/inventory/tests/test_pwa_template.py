"""Tests for PWA (Progressive Web App) functionality."""
from django.template.loader import render_to_string
from django.test import RequestFactory, TestCase


class PWATemplateTests(TestCase):
    """Test that PWA meta tags and service worker are present in base template."""

    def setUp(self):
        self.request_factory = RequestFactory()

    def test_base_template_has_viewport_meta_tag(self):
        """Test that base template includes viewport meta tag for responsive design."""
        request = self.request_factory.get("/")
        html = render_to_string("base.html", {"title": "Test"}, request=request)
        
        self.assertIn('name="viewport"', html)
        self.assertIn('width=device-width, initial-scale=1.0', html)

    def test_base_template_has_theme_color_meta_tag(self):
        """Test that base template includes theme-color meta tag."""
        request = self.request_factory.get("/")
        html = render_to_string("base.html", {"title": "Test"}, request=request)
        
        self.assertIn('name="theme-color"', html)
        self.assertIn('#4B8B3B', html)

    def test_base_template_has_apple_mobile_web_app_meta_tags(self):
        """Test that base template includes Apple mobile web app meta tags."""
        request = self.request_factory.get("/")
        html = render_to_string("base.html", {"title": "Test"}, request=request)
        
        self.assertIn('name="apple-mobile-web-app-capable"', html)
        self.assertIn('name="apple-mobile-web-app-status-bar-style"', html)

    def test_base_template_has_manifest_link(self):
        """Test that base template includes manifest link pointing to /manifest.webmanifest."""
        request = self.request_factory.get("/")
        html = render_to_string("base.html", {"title": "Test"}, request=request)

        self.assertIn('rel="manifest"', html)
        self.assertIn('manifest.webmanifest', html)

    def test_base_template_has_apple_touch_icon(self):
        """Test that base template includes apple-touch-icon link tag."""
        request = self.request_factory.get("/")
        html = render_to_string("base.html", {"title": "Test"}, request=request)
        
        self.assertIn('rel="apple-touch-icon"', html)
        self.assertIn('icon-192x192.png', html)

    def test_base_template_has_service_worker_registration(self):
        """Test that base template includes service worker registration script."""
        request = self.request_factory.get("/")
        html = render_to_string("base.html", {"title": "Test"}, request=request)
        
        self.assertIn("'serviceWorker' in navigator", html)
        self.assertIn('sw.js', html)
        self.assertIn('navigator.serviceWorker.register', html)

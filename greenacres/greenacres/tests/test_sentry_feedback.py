from django.contrib.auth import get_user_model
from django.template.loader import render_to_string
from django.test import RequestFactory, TestCase, override_settings

from greenacres.context_processors import sentry_feedback


SENTRY_DSN = "https://public-key@example.ingest.sentry.io/123"


class SentryFeedbackTests(TestCase):
    def setUp(self):
        self.request_factory = RequestFactory()

    @override_settings(SENTRY_DSN=SENTRY_DSN)
    def test_context_processor_exposes_only_the_public_dsn_key(self):
        assert sentry_feedback(None) == {"sentry_feedback_public_key": "public-key"}

    @override_settings(SENTRY_DSN=SENTRY_DSN)
    def test_base_template_adds_feedback_for_authenticated_users(self):
        request = self.request_factory.get("/")
        request.user = get_user_model().objects.create_user("feedback-user")

        html = render_to_string("base.html", request=request)

        self.assertIn('id="sentry-feedback-button"', html)
        self.assertIn("https://js.sentry-cdn.com/public-key.min.js", html)

    @override_settings(SENTRY_DSN=SENTRY_DSN)
    def test_base_template_does_not_expose_feedback_to_anonymous_visitors(self):
        request = self.request_factory.get("/")

        html = render_to_string("base.html", request=request)

        self.assertNotIn("sentry-feedback-button", html)
        self.assertNotIn("js.sentry-cdn.com", html)

    def test_context_processor_disables_feedback_without_a_dsn(self):
        assert sentry_feedback(None) == {"sentry_feedback_public_key": ""}

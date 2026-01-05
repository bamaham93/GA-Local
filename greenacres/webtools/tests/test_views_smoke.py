import re
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

User = get_user_model()


class WebtoolsAuxViewsSmokeTest(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(username="tester", password="pw")

    # -------- calendar_formatter --------

    def test_calendar_formatter_requires_login(self):
        resp = self.client.get(reverse("calendar_formatter"))
        # @login_required -> redirect to login with ?next=...
        self.assertEqual(resp.status_code, 302)
        self.assertIn("?next=", resp["Location"])

    @patch("webtools.views.FormatterForms", autospec=True)
    def test_calendar_formatter_renders_and_context(self, mock_form_cls):
        self.client.force_login(self.user)

        # Use a tiny stub instead of the real form to avoid heavy deps
        mock_form_instance = object()
        mock_form_cls.return_value = mock_form_instance

        resp = self.client.get(reverse("calendar_formatter"))
        self.assertEqual(resp.status_code, 200)

        # Template and context checks
        self.assertTemplateUsed(resp, "webtools/calendar_formatter.html")
        ctx = resp.context
        self.assertIn("form", ctx)
        self.assertIn("shed", ctx)
        self.assertIn("today", ctx)
        self.assertIs(ctx["form"], mock_form_instance)

        # The view seeds a demo shed dict; just sanity-check keys exist
        self.assertIn("customer", ctx["shed"])
        self.assertIn("size", ctx["shed"])
        self.assertIn("style", ctx["shed"])

        # today string like M/D/YYYY
        self.assertRegex(ctx["today"], r"^\d{1,2}/\d{1,2}/\d{4}$")

    # -------- shed_calculations --------

    def test_shed_calculations_requires_login(self):
        resp = self.client.get(reverse("shed_calculations"))
        self.assertEqual(resp.status_code, 302)
        self.assertIn("?next=", resp["Location"])

    def test_shed_calculations_renders(self):
        self.client.force_login(self.user)
        resp = self.client.get(reverse("shed_calculations"))
        self.assertEqual(resp.status_code, 200)
        self.assertTemplateUsed(resp, "webtools/shed_calculations.html")
        # The view passes an empty dict; we just ensure no crash and correct template.

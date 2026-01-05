# inventory/tests/test_auth_and_params.py
from django.test import TestCase
from django.urls import reverse


class InventoryAuthAndParamsTests(TestCase):
    def test_loads_requires_login(self):
        resp = self.client.get(reverse("loads"))
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/accounts/login", resp["Location"])

    def test_unknown_scope_falls_back_to_scheduled(self):
        self.client.force_login(self._mkuser())
        resp = self.client.get(reverse("loads"), {"scope": "wat"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context["scope"], "scheduled")

    def _mkuser(self):
        from django.contrib.auth import get_user_model

        return get_user_model().objects.create_user(username="u", password="p")

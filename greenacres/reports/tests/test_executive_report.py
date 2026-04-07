# file: reports/tests/test_executive_report.py
"""Tests for the executive report dashboard view."""
from __future__ import annotations

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from inventory.models import Shed


def _make_shed(**kwargs):
    defaults = dict(
        serial="",
        width="10",
        length="12",
        style="M",
        siding_painted=True,
        siding_color="Whi",
        trim_color="Black",
        roofing_color="DBla",
        status="inv",
    )
    defaults.update(kwargs)
    return Shed.objects.create(**defaults)


class ExecutiveReportViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("exec_user", password="pass")

        # 3 inventory sheds: two 10-wide, one 12-wide
        _make_shed(serial="I1", width="10", status="inv")
        _make_shed(serial="I2", width="10", status="inv")
        _make_shed(serial="I3", width="12", status="inv")

        # 2 pipeline sheds (GAGA-coded, ordered): one 10-wide, one 14-wide
        _make_shed(serial="P1", width="10", status="ordd", customer_code="GAGA")
        _make_shed(serial="P2", width="14", status="toord", customer_code="GAGA")

        # Non-GAGA ordered shed — should NOT appear in pipeline
        _make_shed(serial="P3", width="10", status="ordd", customer_code="CUST")

        # Sold shed — should NOT be counted anywhere
        _make_shed(serial="S1", width="10", status="sold")

    def _get(self):
        self.client.login(username="exec_user", password="pass")
        return self.client.get(reverse("executive_report"))

    def test_requires_login(self):
        response = self.client.get(reverse("executive_report"))
        self.assertNotEqual(response.status_code, 200)

    def test_status_200(self):
        response = self._get()
        self.assertEqual(response.status_code, 200)

    def test_summary_counts(self):
        response = self._get()
        self.assertEqual(response.context["inv_count"], 3)
        self.assertEqual(response.context["pipeline_count"], 2)
        self.assertEqual(response.context["total"], 5)

    def test_width_breakdown_rows(self):
        response = self._get()
        rows = {r["label"]: r for r in response.context["width_rows"]}

        # 10-wide: 2 inv + 1 pipeline
        self.assertEqual(rows["10'"]["inv"], 2)
        self.assertEqual(rows["10'"]["pipeline"], 1)
        self.assertEqual(rows["10'"]["total"], 3)

        # 12-wide: 1 inv, 0 pipeline
        self.assertEqual(rows["12'"]["inv"], 1)
        self.assertEqual(rows["12'"]["pipeline"], 0)
        self.assertEqual(rows["12'"]["total"], 1)

        # 14-wide: 0 inv, 1 pipeline
        self.assertEqual(rows["14'"]["inv"], 0)
        self.assertEqual(rows["14'"]["pipeline"], 1)
        self.assertEqual(rows["14'"]["total"], 1)

    def test_inv_width_rows(self):
        response = self._get()
        rows = {r["label"]: r["count"] for r in response.context["inv_width_rows"]}
        self.assertEqual(rows["10'"], 2)
        self.assertEqual(rows["12'"], 1)
        self.assertNotIn("14'", rows)

    def test_pipeline_width_rows(self):
        response = self._get()
        rows = {r["label"]: r["count"] for r in response.context["pipeline_width_rows"]}
        self.assertEqual(rows["10'"], 1)
        self.assertEqual(rows["14'"], 1)
        self.assertNotIn("12'", rows)

    def test_width_rows_sorted_numerically(self):
        response = self._get()
        widths = [r["label"] for r in response.context["width_rows"]]
        self.assertEqual(widths, sorted(widths, key=lambda w: int(w.rstrip("'"))))

    def test_template_used(self):
        response = self._get()
        self.assertTemplateUsed(response, "reports/executive_report.html")

    def test_empty_state(self):
        """When there are no sheds at all the page still renders cleanly."""
        Shed.objects.all().delete()
        response = self._get()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["inv_count"], 0)
        self.assertEqual(response.context["pipeline_count"], 0)
        self.assertEqual(response.context["total"], 0)
        self.assertEqual(response.context["inv_width_rows"], [])
        self.assertEqual(response.context["pipeline_width_rows"], [])
        self.assertEqual(response.context["width_rows"], [])

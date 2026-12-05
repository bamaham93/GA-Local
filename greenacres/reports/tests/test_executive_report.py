# file: reports/tests/test_executive_report.py
"""Tests for the executive report dashboard view."""
from __future__ import annotations

import datetime
import io
import tempfile
from typing import List, Optional
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from inventory.models import Shed, ShedStatusLog
from stores.models import Store

try:
    from pdfminer.high_level import extract_text as _pdfminer_extract_text
except Exception:  # pragma: no cover - optional dependency
    _pdfminer_extract_text = None

try:
    from PyPDF2 import PdfReader as _PdfReader
except Exception:  # pragma: no cover - optional dependency
    _PdfReader = None


def _extract_pdf_text_or_none(pdf_bytes: bytes) -> Optional[str]:
    if _pdfminer_extract_text is not None:
        try:
            with tempfile.NamedTemporaryFile(suffix=".pdf", delete=True) as tmp:
                tmp.write(pdf_bytes)
                tmp.flush()
                text = _pdfminer_extract_text(tmp.name) or ""
                if text and not text.startswith("%PDF"):
                    return text
        except Exception:
            pass

    if _PdfReader is not None:
        try:
            reader = _PdfReader(io.BytesIO(pdf_bytes))
            parts: List[str] = []
            for page in reader.pages:
                parts.append(page.extract_text() or "")
            text = "\n".join(parts).strip()
            if text:
                return text
        except Exception:
            pass

    return None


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


class ExecutiveSaleOriginTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("sale_origin_user", password="pass")
        self.client.force_login(self.user)

    @patch("inventory.services.operational_notifications.send_sold_shed_native_email")
    @patch("inventory.services.operational_notifications.track_sold_email")
    def test_workflows_and_unknown_reconcile(self, track_email, send_email):
        send_email.return_value = {"accepted": False, "attempted": False}
        stock = _make_shed(serial="STOCK1")
        response = self.client.post(
            reverse("sell_shed", args=[stock.pk]), {"customer_code": "CUST1"}
        )
        self.assertIn(response.status_code, (200, 204, 302))
        stock.refresh_from_db()
        self.assertEqual(stock.sale_type, Shed.SaleType.STOCK)

        response = self.client.post(
            reverse("copy_shed_to_order", args=[stock.pk]), {"customer_code": "CUST2"}
        )
        self.assertEqual(response.status_code, 302)
        order = Shed.objects.get(customer_code="CUST2")
        self.assertEqual(order.sale_type, Shed.SaleType.CUSTOMER_ORDER)
        self.client.get(reverse("ordered_shed", args=[order.pk]))
        self.client.post(reverse("receive_shed", args=[order.pk]))
        order.refresh_from_db()
        self.assertEqual(order.status, Shed.Status.SOLD)
        self.assertEqual(order.sale_type, Shed.SaleType.CUSTOMER_ORDER)

        legacy = _make_shed(serial="LEGACY", status=Shed.Status.SOLD)
        ShedStatusLog.objects.create(
            shed=legacy, old_status=Shed.Status.ORDERED, new_status=Shed.Status.SOLD
        )
        response = self.client.get(reverse("executive_report"))
        self.assertEqual(response.context["sold_last_month_count"], 3)
        self.assertEqual(response.context["stock_sale_count"], 1)
        self.assertEqual(response.context["customer_order_count"], 1)
        self.assertEqual(response.context["unknown_sale_count"], 1)
        self.assertContains(response, "Customer orders can move to Sold on arrival")


class ExecutiveReportViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("exec_user", password="pass")
        Store.objects.update(stock_shed_target=0)
        Store.objects.create(
            name="Executive Target Store",
            code="executive-target",
            stock_shed_target=8,
        )
        Store.objects.create(
            name="Executive Inactive Store",
            code="executive-inactive",
            stock_shed_target=99,
            active=False,
        )

        # 3 inventory sheds: two 10-wide, one 12-wide
        _make_shed(serial="I1", width="10", status="inv")
        _make_shed(serial="I2", width="10", status="inv")
        _make_shed(serial="I3", width="12", status="inv")

        # 2 pipeline sheds (GAGA-coded, ordered): one 10-wide, one 14-wide
        _make_shed(serial="P1", width="10", status="ordd", customer_code="GAGA")
        _make_shed(serial="P2", width="14", status="toord", customer_code="GAGA")

        # Non-GAGA ordered shed — should NOT appear in pipeline
        _make_shed(serial="P3", width="10", status="ordd", customer_code="CUST")

        # Sold shed — old, no status log entry — should NOT appear in sold-last-30-days
        _make_shed(serial="S1", width="10", status="sold")

        # Sold sheds with recent ShedStatusLog entry (within 30 days)
        shed_sl1 = _make_shed(serial="SL1", width="10", status="sold")
        shed_sl2 = _make_shed(serial="SL2", width="12", status="sold")
        shed_sl4 = _make_shed(serial="SL4", width="8", status="sold")
        ShedStatusLog.objects.create(shed=shed_sl1, old_status="inv", new_status="sold")
        ShedStatusLog.objects.create(shed=shed_sl2, old_status="inv", new_status="sold")
        ShedStatusLog.objects.create(shed=shed_sl4, old_status="inv", new_status="sold")

        # Sold shed with old ShedStatusLog entry (>30 days ago) — should NOT count
        old_dt = timezone.now() - datetime.timedelta(days=60)
        shed_sl3 = _make_shed(serial="SL3", width="10", status="sold")
        log = ShedStatusLog.objects.create(
            shed=shed_sl3, old_status="inv", new_status="sold"
        )
        ShedStatusLog.objects.filter(pk=log.pk).update(timestamp=old_dt)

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

    def test_stock_shed_target_gap(self):
        response = self._get()
        self.assertEqual(response.context["stock_shed_target"], 8)
        self.assertEqual(response.context["stock_shed_gap"], 5)
        self.assertEqual(response.context["stock_shed_gap_after_pipeline"], -3)

    def test_stock_shed_gap_after_pipeline_can_be_negative(self):
        response = self._get()
        self.assertEqual(response.context["stock_shed_gap_after_pipeline"], -3)

    def test_stock_shed_gap_after_pipeline_can_be_positive(self):
        Store.objects.filter(code="executive-target").update(stock_shed_target=4)
        response = self._get()
        self.assertEqual(response.context["stock_shed_target"], 4)
        self.assertEqual(response.context["stock_shed_gap_after_pipeline"], 1)

    def test_after_pipeline_over_target_renders_positive_value_with_tooltip(self):
        Store.objects.filter(code="executive-target").update(stock_shed_target=4)
        response = self._get()
        self.assertContains(response, "+1")
        self.assertContains(
            response,
            "Current + on order minus stock target. Positive means above target after pipeline; negative means still short.",
        )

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
        rows = {r["label"]: r["inv"] for r in response.context["width_rows"]}
        self.assertEqual(rows["10'"], 2)
        self.assertEqual(rows["12'"], 1)
        self.assertEqual(rows.get("14'", 0), 0)

    def test_pipeline_width_rows(self):
        response = self._get()
        rows = {r["label"]: r["pipeline"] for r in response.context["width_rows"]}
        self.assertEqual(rows["10'"], 1)
        self.assertEqual(rows["14'"], 1)
        self.assertEqual(rows.get("12'", 0), 0)

    def test_width_rows_sorted_numerically(self):
        response = self._get()
        widths = [r["label"] for r in response.context["width_rows"]]
        self.assertEqual(widths, sorted(widths, key=lambda w: int(w.rstrip("'"))))

    def test_template_used(self):
        response = self._get()
        self.assertTemplateUsed(response, "reports/executive_report.html")
        self.assertEqual(response.context["title"], "Executive Report")

    def test_page_links_to_pdf_export(self):
        response = self._get()
        self.assertContains(response, reverse("executive_report_pdf"))
        self.assertContains(response, "Download PDF")

    def test_sold_last_month_count(self):
        response = self._get()
        # SL1 (10-wide), SL2 (12-wide), and SL4 (8-wide) have recent status
        # log entries;
        # S1 has no status log entry; SL3 has an old status log entry
        self.assertEqual(response.context["sold_last_month_count"], 3)

    def test_sold_last_month_width_rows(self):
        response = self._get()
        rows = {r["label"]: r["count"] for r in response.context["sold_last_month_width_rows"]}
        self.assertEqual(rows["8'"], 1)
        self.assertEqual(rows["10'"], 1)
        self.assertEqual(rows["12'"], 1)
        self.assertNotIn("14'", rows)

    def test_sold_last_month_width_rows_sorted_numerically(self):
        response = self._get()
        widths = [r["label"] for r in response.context["sold_last_month_width_rows"]]
        self.assertEqual(widths, sorted(widths, key=lambda w: int(w.rstrip("'"))))

    def test_inventory_chart_rows_include_bar_metrics(self):
        response = self._get()
        rows = {r["label"]: r for r in response.context["inventory_chart_rows"]}

        self.assertEqual(rows["10'"]["total"], 3)
        self.assertEqual(rows["10'"]["inv"], 2)
        self.assertEqual(rows["10'"]["pipeline"], 1)
        self.assertAlmostEqual(rows["10'"]["bar_pct"], 100.0)
        self.assertAlmostEqual(rows["10'"]["inv_pct"], 66.67, places=2)
        self.assertAlmostEqual(rows["10'"]["pipeline_pct"], 33.33, places=2)

    def test_sales_chart_rows_include_zero_sales_widths(self):
        response = self._get()
        rows = {r["label"]: r for r in response.context["sales_chart_rows"]}

        self.assertEqual(rows["8'"]["sold"], 1)
        self.assertEqual(rows["8'"]["total"], 0)
        self.assertAlmostEqual(rows["8'"]["bar_pct"], 100.0)

        self.assertEqual(rows["14'"]["sold"], 0)
        self.assertEqual(rows["14'"]["total"], 1)
        self.assertEqual(rows["14'"]["bar_pct"], 0)

    def test_months_of_supply_rows_avoid_divide_by_zero(self):
        response = self._get()
        rows = {r["label"]: r for r in response.context["months_of_supply_rows"]}

        self.assertEqual(rows["8'"]["months_of_supply"], 0.0)
        self.assertEqual(rows["10'"]["months_of_supply"], 3.0)
        self.assertEqual(rows["12'"]["months_of_supply"], 1.0)
        self.assertIsNone(rows["14'"]["months_of_supply"])

    def test_empty_state(self):
        """When there are no sheds at all the page still renders cleanly."""
        Shed.objects.all().delete()
        response = self._get()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["inv_count"], 0)
        self.assertEqual(response.context["pipeline_count"], 0)
        self.assertEqual(response.context["total"], 0)
        self.assertEqual(response.context["width_rows"], [])
        self.assertEqual(response.context["inventory_chart_rows"], [])
        self.assertEqual(response.context["sold_last_month_count"], 0)
        self.assertEqual(response.context["sold_last_month_width_rows"], [])
        self.assertEqual(response.context["sales_chart_rows"], [])
        self.assertEqual(response.context["months_of_supply_rows"], [])

    def test_pdf_requires_login(self):
        response = self.client.get(reverse("executive_report_pdf"))
        self.assertNotEqual(response.status_code, 200)

    def test_pdf_endpoint_returns_downloadable_pdf(self):
        self.client.login(username="exec_user", password="pass")
        response = self.client.get(reverse("executive_report_pdf"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertEqual(
            response["Content-Disposition"],
            'attachment; filename="executive_report.pdf"',
        )
        self.assertTrue(response.content.startswith(b"%PDF"))
        self.assertGreater(len(response.content), 1000)

    def test_pdf_contains_report_snapshot_when_extractor_available(self):
        self.client.login(username="exec_user", password="pass")
        Store.objects.filter(code="executive-target").update(stock_shed_target=4)
        response = self.client.get(reverse("executive_report_pdf"))
        text = _extract_pdf_text_or_none(response.content)
        if text is None:
            self.skipTest("Install pdfminer.six or PyPDF2 to assert PDF text")

        self.assertIn("Executive Report", text)
        self.assertIn("Inventory + Pipeline / Target", text)
        self.assertIn("+1 above target", text)
        self.assertIn("Directional Months of Supply", text)

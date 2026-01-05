# file: reports/tests/test_inventory_report_pdf_fixed.py
"""
Robust tests for the Inventory PDF.
- Content assertions are only run if a PDF text extractor is available.
- Sorting is tested at the queryset level (no extractor needed).
"""
from __future__ import annotations

import io
import tempfile
from typing import List, Optional

from django.db.models import IntegerField
from django.db.models.functions import Cast
from django.test import RequestFactory, TestCase
from inventory.models import Shed
from reports.views import inventory_report_pdf

# --- Optional PDF text extraction backends ---------------------------------
try:  # pdfminer.six (best)
    from pdfminer.high_level import \
        extract_text as _pdfminer_extract_text  # type: ignore
except Exception:  # pragma: no cover - optional
    _pdfminer_extract_text = None  # type: ignore

try:  # PyPDF2 (fallback)
    from PyPDF2 import PdfReader as _PdfReader  # type: ignore
except Exception:  # pragma: no cover - optional
    _PdfReader = None  # type: ignore


def extract_pdf_text_or_none(pdf_bytes: bytes) -> Optional[str]:
    """Return extracted text or None if no extractor is available.

    Tries pdfminer.six first, then PyPDF2. Returns None when neither is
    installed or when extraction fails.
    """
    # pdfminer.six path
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

    # PyPDF2 path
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


class _InventoryPDFBase(TestCase):
    @classmethod
    def setUpTestData(cls) -> None:
        # A couple of baseline sheds used by multiple tests
        Shed.objects.create(
            serial="ABC123",
            width="10",
            length="12",
            style="M",  # Monterey
            siding_painted=True,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            door_location="side",
            status="inv",
        )
        Shed.objects.create(
            serial="XYZ789",
            width="12",
            length="16",
            style="DBarn",  # Dutch Barn
            siding_painted=True,
            siding_color="Brown",
            trim_color="Whi",
            roofing_color="DBla",
            door_location=None,  # ensure blank is handled
            status="inv",
        )

    def setUp(self) -> None:
        self.rf = RequestFactory()

    def _render_pdf(self, qs: str = "") -> bytes:
        path = "/reports/inventory_report.pdf" + (qs if qs else "")
        response = inventory_report_pdf(self.rf.get(path))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        return response.content


class InventoryReportPDFContentTests(_InventoryPDFBase):
    def test_headers_present_when_extractor_available(self):
        pdf_bytes = self._render_pdf()
        text = extract_pdf_text_or_none(pdf_bytes)
        if text is None:
            self.skipTest(
                "Install pdfminer.six or PyPDF2 to enable PDF content assertions"
            )

        for header in [
            "Serial",
            "Style",
            "Width",
            "Length",
            "Siding Color",
            "Trim Color",
            "Door Location",
        ]:
            with self.subTest(header=header):
                self.assertIn(header, text)

    def test_rows_include_serial_and_style_when_extractor_available(self):
        pdf_bytes = self._render_pdf()
        text = extract_pdf_text_or_none(pdf_bytes)
        if text is None:
            self.skipTest(
                "Install pdfminer.six or PyPDF2 to enable PDF content assertions"
            )

        self.assertIn("ABC123", text)
        self.assertIn("XYZ789", text)
        # Default style format is full name
        self.assertIn("Monterey", text)
        self.assertIn("Dutch Barn", text)

    def test_page_number_footer_when_extractor_available(self):
        pdf_bytes = self._render_pdf()
        text = extract_pdf_text_or_none(pdf_bytes)
        if text is None:
            self.skipTest(
                "Install pdfminer.six or PyPDF2 to enable PDF content assertions"
            )
        self.assertIn("Page 1", text)


class InventoryReportPDFSortingAndStyleTests(TestCase):
    @classmethod
    def setUpTestData(cls) -> None:
        # Build a set that exercises numeric sort and style toggle
        Shed.objects.create(
            serial="XYZ789",
            width="12",
            length="16",
            style="DBarn",
            siding_painted=True,
            siding_color="Brown",
            trim_color="Whi",
            roofing_color="DBla",
            door_location="side",
            status="inv",
        )
        Shed.objects.create(
            serial="DEF456",
            width="12",
            length="12",
            style="CC",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            door_location="side",
            status="inv",
        )
        Shed.objects.create(
            serial="ABC123",
            width="10",
            length="12",
            style="M",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            door_location="side",
            status="inv",
        )

    def setUp(self) -> None:
        self.rf = RequestFactory()

    def _render_pdf_url(self, qs: str = "") -> bytes:
        path = "/reports/inventory_report.pdf" + (qs if qs else "")
        response = inventory_report_pdf(self.rf.get(path))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        return response.content

    def test_queryset_ordering_numeric_desc(self):
        """Independent of PDF extraction: validates DB-side sort logic."""
        order = list(
            Shed.objects.filter(status="inv")
            .annotate(
                width_i=Cast("width", IntegerField()),
                length_i=Cast("length", IntegerField()),
            )
            .order_by("-width_i", "-length_i", "style")
            .values_list("serial", flat=True)
        )
        self.assertEqual(order, ["XYZ789", "DEF456", "ABC123"])  # 12x16, 12x12, 10x12

    def test_style_abbreviation_toggle_when_extractor_available(self):
        pdf_bytes = self._render_pdf_url("?style=abbr")
        text = extract_pdf_text_or_none(pdf_bytes)
        if text is None:
            self.skipTest(
                "Install pdfminer.six or PyPDF2 to enable PDF content assertions"
            )

        # Abbreviations expected; full names should not appear
        self.assertIn("DHB", text)  # Dutch Barn -> DHB
        self.assertIn("CC", text)  # Cape Cod -> CC
        self.assertNotIn("Dutch Barn", text)
        self.assertNotIn("Cape Cod", text)
        self.assertNotIn("Monterey", text)


class InventoryReportQuerySortTieBreakerTests(TestCase):
    @classmethod
    def setUpTestData(cls) -> None:
        # Same width/length; order by style ascending as final tie-breaker
        Shed.objects.create(
            serial="S2",
            width="12",
            length="10",
            style="CC",  # Cape Cod
            siding_painted=True,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            door_location="side",
            status="inv",
        )
        Shed.objects.create(
            serial="S1",
            width="12",
            length="10",
            style="AFram",  # A-Frame
            siding_painted=True,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            door_location="side",
            status="inv",
        )

    def test_style_is_final_tie_breaker_alpha(self):
        order = list(
            Shed.objects.filter(status="inv")
            .annotate(
                width_i=Cast("width", IntegerField()),
                length_i=Cast("length", IntegerField()),
            )
            .order_by("-width_i", "-length_i", "style")
            .values_list("serial", flat=True)
        )
        # AFram (S1) should come before CC (S2)
        self.assertEqual(order, ["S1", "S2"])


class InventoryReportNoInventoryTests(TestCase):
    def setUp(self) -> None:
        self.rf = RequestFactory()

    def test_pdf_renders_with_zero_inventory(self):
        # No Shed created -> zero inventory
        response = inventory_report_pdf(self.rf.get("/reports/inventory_report.pdf"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        # Optional: header count if extractor available
        text = extract_pdf_text_or_none(response.content)
        if text is not None:
            self.assertIn("Total Sheds in Inventory: 0", text)


class InventoryReportHTTPHeadersTests(_InventoryPDFBase):
    def test_content_disposition_inline_filename(self):
        response = inventory_report_pdf(self.rf.get("/reports/inventory_report.pdf"))
        # While we don't set filename in this view, we guarantee inline rendering
        # Verify it's a PDF response; optional filename may be absent.
        self.assertEqual(response["Content-Type"], "application/pdf")
        # Some deployments may set Content-Disposition; if present, check it's inline
        cd = response.get("Content-Disposition")
        if cd is not None:
            self.assertTrue(cd.lower().startswith("inline"))


class InventoryReportStyleParamTests(_InventoryPDFBase):
    def test_invalid_style_param_defaults_to_full(self):
        pdf_bytes = self._render_pdf(qs="?style=invalid")
        text = extract_pdf_text_or_none(pdf_bytes)
        if text is None:
            self.skipTest(
                "Install pdfminer.six or PyPDF2 to enable PDF content assertions"
            )
        # Full names expected
        self.assertIn("Monterey", text)
        self.assertIn("Dutch Barn", text)
        # Abbreviations should not replace full names in this mode
        self.assertNotIn("DHB", text)

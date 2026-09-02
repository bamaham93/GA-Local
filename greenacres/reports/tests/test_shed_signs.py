from __future__ import annotations

from io import BytesIO

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from inventory.models import Shed
from pypdf import PdfReader
from reports.shed_signs import resolve_shed_sign_fonts


class ShedSignsPDFTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username="sign_user", password="pass")

    def _create_shed(self, serial, *, style="M", width="12", length="20", status="inv"):
        return Shed.objects.create(
            serial=serial,
            width=width,
            length=length,
            style=style,
            siding_painted=True,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status=status,
        )

    def _pdf_text(self, content):
        reader = PdfReader(BytesIO(content))
        return "\n".join(page.extract_text() or "" for page in reader.pages)

    def test_pdf_requires_login(self):
        response = self.client.get(reverse("shed_signs_pdf"))

        self.assertNotEqual(response.status_code, 200)

    def test_endpoint_returns_downloadable_pdf_with_shed_sign_content(self):
        self.client.force_login(self.user)
        self._create_shed("SIGN1", style="DBarn", width="12", length="20")

        response = self.client.get(reverse("shed_signs_pdf"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertEqual(
            response["Content-Disposition"],
            'inline; filename="shed_signs.pdf"',
        )
        self.assertTrue(response.content.startswith(b"%PDF"))

        text = self._pdf_text(response.content)
        self.assertIn("Dutch Barn", text)
        self.assertIn("12' WIDE", text)
        self.assertIn("20' LONG", text)
        self.assertIn("SIGN1", text)
        self.assertNotIn("STYLE - LENGTH - WIDTH", text)

        ordered_text = text.replace("\n", " ")
        self.assertLess(
            ordered_text.index("Dutch Barn"),
            ordered_text.index("12' WIDE"),
        )
        self.assertLess(
            ordered_text.index("12' WIDE"),
            ordered_text.index("20' LONG"),
        )

    def test_inventory_path_alias_returns_shed_sign_pdf(self):
        self.client.force_login(self.user)
        self._create_shed("SIGN1", style="DBarn", width="12", length="20")

        response = self.client.get("/inventory/shed_signs/pdf")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertTrue(response.content.startswith(b"%PDF"))

    def test_report_path_aliases_return_shed_sign_pdf(self):
        self.client.force_login(self.user)
        self._create_shed("SIGN1", style="DBarn", width="12", length="20")

        for path in [
            "/reports/shed-signs/pdf",
            "/reports/shed_signs/pdf",
            "/reports/shed_signs/pdf/",
        ]:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response["Content-Type"], "application/pdf")
                self.assertTrue(response.content.startswith(b"%PDF"))

    def test_pdf_uses_inventory_explorer_filters(self):
        self.client.force_login(self.user)
        self._create_shed("SIGN1", style="DBarn", width="12", length="20")
        self._create_shed("SIGN2", style="CC", width="10", length="16")

        response = self.client.get(reverse("shed_signs_pdf"), {"style": "CC"})

        text = self._pdf_text(response.content)
        self.assertIn("Cape Cod", text)
        self.assertIn("16' LONG", text)
        self.assertIn("10' WIDE", text)
        self.assertNotIn("Dutch Barn", text)

    def test_pdf_uses_all_garages_inventory_explorer_filter(self):
        self.client.force_login(self.user)
        self._create_shed("SIGN1", style=Shed.Style.A_FRAME_GARAGE)
        self._create_shed("SIGN2", style=Shed.Style.CAPE_COD_GARAGE)
        self._create_shed("SIGN3", style="M")

        response = self.client.get(reverse("shed_signs_pdf"), {"style": "garages"})

        text = self._pdf_text(response.content)
        self.assertIn("A-Frame Garage", text)
        self.assertIn("Cape Cod Garage", text)
        self.assertNotIn("Monterey", text)

    def test_pdf_places_six_signs_per_page(self):
        self.client.force_login(self.user)
        for index in range(7):
            self._create_shed(f"SIGN{index}", style="M", width="12", length="20")

        response = self.client.get(reverse("shed_signs_pdf"))

        reader = PdfReader(BytesIO(response.content))
        self.assertEqual(len(reader.pages), 2)

    def test_inventory_explorer_links_to_shed_sign_pdf(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("inventory_explorer"))

        self.assertContains(response, 'id="shed-signs-pdf-link"', html=False)
        self.assertContains(response, reverse("shed_signs_pdf"))
        self.assertContains(response, "Shed Signs PDF")

    def test_noto_serif_font_asset_is_registered(self):
        fonts = resolve_shed_sign_fonts()

        self.assertEqual(fonts.primary, "ShedSign-Regular400Italic")

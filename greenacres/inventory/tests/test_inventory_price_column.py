"""The inventory page shows each shed's website price in place of Review."""

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from inventory.models import Shed

User = get_user_model()


class InventoryPriceColumnTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_user("pricecol", password="pw"))

    def _shed(self, serial, regular=None, sale=None):
        return Shed.objects.create(
            serial=serial,
            width=Shed.Width.W10,
            length=Shed.Length.L16,
            style=Shed.Style.MONTEREY,
            siding_painted=True,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.Color.BLACK,
            status=Shed.Status.INVENTORY,
            website_regular_price=regular,
            website_sale_price=sale,
        )

    def _cell(self, html, serial):
        row = html.split(serial, 1)[1]
        return row.split('data-label="Price"', 1)[1].split("</td>", 1)[0]

    def test_price_replaces_review_column(self):
        self._shed("P-NONE")
        html = self.client.get(reverse("home")).content.decode()
        self.assertIn("<th>Price</th>", html)
        self.assertNotIn('data-label="Review"', html)

    def test_sale_price_in_red_with_tooltip(self):
        self._shed("P-SALE", regular=Decimal("5200.00"), sale=Decimal("4675.50"))
        cell = self._cell(self.client.get(reverse("home")).content.decode(), "P-SALE")
        self.assertIn("text-danger", cell)
        self.assertIn("$4,675.50", cell)
        self.assertIn('data-sort="4675.50"', cell)
        self.assertIn("Sale price from the website (retail $5,200)", cell)

    def test_retail_price_in_black_when_no_sale(self):
        self._shed("P-RETAIL", regular=Decimal("3900.00"))
        cell = self._cell(self.client.get(reverse("home")).content.decode(), "P-RETAIL")
        self.assertNotIn("text-danger", cell)
        self.assertIn("$3,900", cell)
        self.assertIn("Retail price from the website (no sale price)", cell)

    def test_no_price_yet(self):
        self._shed("P-NONE")
        cell = self._cell(self.client.get(reverse("home")).content.decode(), "P-NONE")
        self.assertIn("No website price saved for this shed yet", cell)
        self.assertIn('data-sort="-1"', cell)

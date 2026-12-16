from decimal import Decimal

from django.contrib.auth import get_user_model
from django.http import QueryDict
from django.test import Client, TestCase
from django.urls import reverse
from inventory.models import Shed
from reports.querying.inventory_explorer import build_queryset, parse_params


class InventoryExplorerPriceTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(username="prices", password="pw")
        self.client = Client()
        self.client.force_login(user)
        Shed.objects.create(
            serial="ONSALE",
            width=12,
            length=16,
            style="M",
            status="inv",
            website_regular_price=Decimal("8131.00"),
            website_sale_price=Decimal("6803.00"),
        )
        Shed.objects.create(
            serial="FULL",
            width=12,
            length=28,
            style="M",
            status="inv",
            website_regular_price=Decimal("19179.16"),
        )
        Shed.objects.create(serial="NOPRICE", width=8, length=10, style="M", status="inv")

    def _serials(self, query):
        params = parse_params(QueryDict(query))
        return sorted(build_queryset(params).values_list("serial", flat=True))

    def test_json_includes_retail_sale_and_customer_price(self):
        data = self.client.get(reverse("inventory_explorer_data")).json()
        by_serial = {shed["serial"]: shed for shed in data["sheds"]}

        self.assertEqual(by_serial["ONSALE"]["website_regular_price"], 8131.0)
        self.assertEqual(by_serial["ONSALE"]["website_sale_price"], 6803.0)
        self.assertEqual(by_serial["ONSALE"]["website_price"], 6803.0)
        self.assertEqual(by_serial["FULL"]["website_price"], 19179.16)
        self.assertIsNone(by_serial["FULL"]["website_sale_price"])
        self.assertIsNone(by_serial["NOPRICE"]["website_price"])

    def test_price_filter_uses_sale_price_when_on_sale(self):
        # ONSALE's retail (8,131) is over 7,000 but its sale price (6,803) is not.
        self.assertEqual(self._serials("max_price=7000"), ["ONSALE"])
        self.assertEqual(self._serials("min_price=7000"), ["FULL"])
        self.assertEqual(self._serials("min_price=6000&max_price=20000"), ["FULL", "ONSALE"])

    def test_no_price_filter_keeps_unpriced_sheds(self):
        self.assertEqual(self._serials(""), ["FULL", "NOPRICE", "ONSALE"])

    def test_bad_price_filter_is_ignored(self):
        self.assertEqual(self._serials("min_price=abc"), ["FULL", "NOPRICE", "ONSALE"])

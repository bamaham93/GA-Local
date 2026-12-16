from decimal import Decimal
from io import StringIO
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from bs4 import BeautifulSoup
from django.core.management import call_command
from django.test import TestCase, override_settings
from inventory.models import Shed
from webtools import webtools_colab
from webtools.listing_prices import (
    parse_amount,
    parse_card_prices,
    parse_price_filter,
    save_shed_listing_prices,
)
from webtools.models import SerialAlias

FIXTURE = Path(__file__).parent / "fixtures" / "shed_price_cards.html"


def _card(html):
    return BeautifulSoup(html, "html.parser").select_one("li")


def _price_html(inner):
    return f'<li class="product"><span class="price">{inner}</span></li>'


def _amount(text):
    return (
        '<span class="woocommerce-Price-amount amount"><bdi>'
        f'<span class="woocommerce-Price-currencySymbol">$</span>{text}</bdi></span>'
    )


@pytest.mark.parametrize(
    "text, expected",
    [
        ("$6,795.00", Decimal("6795.00")),
        ("5,096.25", Decimal("5096.25")),
        ("$210", Decimal("210.00")),
        ("$0.00", None),
        ("", None),
        ("Call for price", None),
        ("1.2.3", None),
    ],
)
def test_parse_amount(text, expected):
    assert parse_amount(text) == expected


def test_sale_card_reads_struck_retail_and_red_sale_price():
    html = _price_html(
        f'<del aria-hidden="true">{_amount("6,795.00")}</del> '
        '<span class="screen-reader-text">Original price was: $6,795.00.</span>'
        f'<ins aria-hidden="true">{_amount("5,096.25")}</ins>'
    )
    assert parse_card_prices(_card(html)) == (Decimal("6795.00"), Decimal("5096.25"))


def test_card_without_sale_has_retail_only():
    html = _price_html(_amount("19,179.16"))
    assert parse_card_prices(_card(html)) == (Decimal("19179.16"), None)


@pytest.mark.parametrize(
    "inner",
    [
        "",  # empty price block
        f"{_amount('500.00')} &ndash; {_amount('900.00')}",  # variation range
        f"<del>{_amount('500.00')}</del>",  # struck price with no sale price
        _amount("0.00"),  # zero is "no price", never a real price
    ],
)
def test_unreadable_prices_give_nothing(inner):
    assert parse_card_prices(_card(_price_html(inner))) == (None, None)


def test_card_with_no_price_element():
    assert parse_card_prices(_card('<li class="product"></li>')) == (None, None)


@pytest.mark.parametrize(
    "value, expected",
    [("5000", Decimal("5000")), ("$5,000.50", Decimal("5000.50")), ("", None), ("abc", None)],
)
def test_parse_price_filter(value, expected):
    assert parse_price_filter(value) == expected


@patch("webtools.webtools_colab.requests.get")
def test_standard_scraper_returns_prices(mock_get):
    mock_get.return_value = Mock(content=FIXTURE.read_bytes())

    items = {item["serial"]: item for item in webtools_colab.run()}

    assert items["LS254006"]["regular_price"] == Decimal("8131.00")
    assert items["LS254006"]["sale_price"] == Decimal("6803.00")
    assert items["LS254065"]["regular_price"] == Decimal("19179.16")
    assert items["LS254065"]["sale_price"] is None
    assert items["LS254100"]["regular_price"] is None
    assert items["LS254100"]["sale_price"] is None


@patch("webtools.InventoryInterface.requests.get")
def test_clearance_scraper_returns_prices(mock_get):
    from webtools.InventoryInterface import get_clearance_sheds

    html = f"""
    <ul><li class="product product_cat-clearance-sheds sale">
      <h2 class="woocommerce-loop-product__title">8x10 Deluxe Painted Provincial Shed</h2>
      <span class="gtm4wp_productdata" data-gtm4wp_product_data='{{"sku":"LS244046"}}'></span>
      <a class="woocommerce-LoopProduct-link" href="https://example.com/ls244046/"></a>
      <span class="price"><del>{_amount("7,505.00")}</del><ins>{_amount("5,052.60")}</ins></span>
    </li></ul>
    """
    mock_get.return_value = Mock(status_code=200, text=html)

    [item] = get_clearance_sheds()

    assert item["regular_price"] == Decimal("7505.00")
    assert item["sale_price"] == Decimal("5052.60")


def _make_shed(serial, **overrides):
    defaults = dict(
        serial=serial,
        width=Shed.Width.W10,
        length=Shed.Length.L16,
        style=Shed.Style.MONTEREY,
        siding_color=Shed.Color.WHITE,
        trim_color=Shed.Color.BLACK,
        roofing_color=Shed.RoofingColor.DUAL_BLACK,
        status=Shed.Status.INVENTORY,
    )
    defaults.update(overrides)
    return Shed.objects.create(**defaults)


class SaveShedListingPricesTests(TestCase):
    def test_saves_latest_prices_on_matching_inventory_sheds(self):
        on_sale = _make_shed("LS254006")
        full_price = _make_shed(
            "LS254065",
            website_regular_price=Decimal("1.00"),
            website_sale_price=Decimal("0.50"),
        )
        sold = _make_shed("LS254999", status=Shed.Status.SOLD)

        updated = save_shed_listing_prices(
            {
                "standard": [
                    {"serial": "LS254006", "regular_price": Decimal("8131.00"), "sale_price": Decimal("6803.00")},
                    {"serial": "ls254065", "regular_price": Decimal("19179.16"), "sale_price": None},
                    {"serial": "LS254999", "regular_price": Decimal("5000.00"), "sale_price": None},
                    {"serial": "LS000000", "regular_price": Decimal("10.00"), "sale_price": None},
                ],
                "clearance": [],
            }
        )

        self.assertEqual(updated, 2)
        on_sale.refresh_from_db()
        full_price.refresh_from_db()
        sold.refresh_from_db()
        self.assertEqual(on_sale.website_regular_price, Decimal("8131.00"))
        self.assertEqual(on_sale.website_sale_price, Decimal("6803.00"))
        self.assertEqual(on_sale.website_price, Decimal("6803.00"))
        self.assertIsNotNone(on_sale.website_price_checked_at)
        # A shed that comes off sale loses its old sale price.
        self.assertEqual(full_price.website_regular_price, Decimal("19179.16"))
        self.assertIsNone(full_price.website_sale_price)
        self.assertEqual(full_price.website_price, Decimal("19179.16"))
        # Sold sheds keep whatever they had.
        self.assertIsNone(sold.website_regular_price)

    def test_listing_without_a_price_does_not_wipe_stored_prices(self):
        shed = _make_shed(
            "LS254100",
            website_regular_price=Decimal("4000.00"),
            website_sale_price=Decimal("3500.00"),
        )

        updated = save_shed_listing_prices(
            {"standard": [{"serial": "LS254100", "regular_price": None, "sale_price": None}]}
        )

        self.assertEqual(updated, 0)
        shed.refresh_from_db()
        self.assertEqual(shed.website_regular_price, Decimal("4000.00"))
        self.assertEqual(shed.website_sale_price, Decimal("3500.00"))

    def test_uses_serial_aliases(self):
        shed = _make_shed("LS254200")
        SerialAlias.objects.create(photo_serial="LS230001", actual_serial="LS254200")

        save_shed_listing_prices(
            {"clearance": [{"serial": "LS230001", "regular_price": Decimal("3000.00"), "sale_price": Decimal("2500.00")}]}
        )

        shed.refresh_from_db()
        self.assertEqual(shed.website_sale_price, Decimal("2500.00"))


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "price-cmd"}}
)
class UpdateWebsiteListingsSavesPricesTests(TestCase):
    @patch("webtools.management.commands.update_website_listings.get_website_listings")
    def test_nightly_refresh_saves_prices(self, mock_listings):
        shed = _make_shed("LS254006")
        mock_listings.return_value = {
            "standard": [
                {"serial": "LS254006", "regular_price": Decimal("8131.00"), "sale_price": Decimal("6803.00")}
            ],
            "clearance": [],
        }
        out = StringIO()

        call_command("update_website_listings", stdout=out)

        shed.refresh_from_db()
        self.assertEqual(shed.website_sale_price, Decimal("6803.00"))
        self.assertIn("Saved website prices on 1 sheds", out.getvalue())

    @patch("webtools.management.commands.update_website_listings.save_shed_listing_prices")
    @patch("webtools.management.commands.update_website_listings.get_website_listings")
    def test_price_failure_does_not_fail_the_refresh(self, mock_listings, mock_save):
        mock_listings.return_value = {"standard": [], "clearance": []}
        mock_save.side_effect = RuntimeError("boom")
        out = StringIO()

        call_command("update_website_listings", stdout=out)

        self.assertIn("Successfully updated cache", out.getvalue())

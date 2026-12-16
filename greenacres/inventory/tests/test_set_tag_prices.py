from decimal import Decimal
from io import StringIO
from unittest.mock import patch

import pytest
from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from inventory.services.set_tag_audit_refresh import parse_cards, refresh
from inventory.services.set_tag_prices import save_set_tag_prices
from inventory.set_tag_audit import PAGES, deduplicate
from inventory.set_tag_models import SetTagAuditSnapshot, SetTagItem
from inventory.tests.test_set_tag_audit import BASE, listing, snapshots

pytestmark = pytest.mark.fast


def amount(value):
    return (
        '<span class="woocommerce-Price-amount amount"><bdi>'
        '<span class="woocommerce-Price-currencySymbol">$</span>'
        f"{value}</bdi></span>"
    )


def card(slug, sku, price_html, classes="product-type-simple"):
    return (
        f'<li class="product product_cat-in-stock-dining {classes}" '
        f'data-product_sku="{sku}"><a href="{BASE}{slug}/">'
        f'<h2 class="woocommerce-loop-product__title">{slug}</h2>'
        f'<span class="price">{price_html}</span></a>IN STOCK</li>'
    )


ON_SALE = (
    f'<del aria-hidden="true">{amount("4,532.00")}</del> '
    '<span class="screen-reader-text">Original price was: $4,532.00.</span>'
    f'<ins aria-hidden="true">{amount("3,614.00")}</ins>'
)


def test_parser_reads_retail_and_sale_prices_from_furniture_cards():
    html = "<ul>{}{}{}{}</ul>".format(
        card("comfo-back-48-round-counter-table-set", "766188 / 753096", ON_SALE),
        card("great-bay-counter-set", "766194", amount("1,275.00")),
        card("bristol-48-round-table-set", "BGGCDT0048", "", "product-type-variable"),
        card(
            "9-push-button-tilt-umbrellas",
            "125666",
            amount("210.00"),
            "product-type-variable",
        ),
    )
    rows = parse_cards(html, "stock")
    prices = [(r["regular_price"], r["sale_price"]) for r in rows]
    assert prices == [
        ("4532.00", "3614.00"),
        ("1275.00", None),
        (None, None),
        # A variable product's single "from" price is not one set's price.
        (None, None),
    ]


def test_merged_listing_keeps_a_price_from_either_page():
    merged = deduplicate(
        [
            listing("bristol", "0007"),
            {
                **listing("bristol", "0007"),
                "sources": ["sale"],
                "regular_price": "999.00",
                "sale_price": "799.00",
            },
        ]
    )[0]
    assert (merged["regular_price"], merged["sale_price"]) == ("999.00", "799.00")


def store(rows, complete=True):
    for name, data in snapshots(rows).items():
        SetTagAuditSnapshot.objects.update_or_create(
            source=name, defaults={"data": {**data, "complete": complete}}
        )


class SaveSetTagPricesTests(TestCase):
    def item(self, title="Bristol Counter", **kwargs):
        kwargs.setdefault("location", "Marietta")
        return SetTagItem.objects.create(description=title, **kwargs)

    def test_unique_sku_match_saves_both_prices(self):
        item = self.item(item_number="0007")
        store([listing("bristol", "0007", regular_price="4532.00", sale_price="3614.00")])

        self.assertEqual(save_set_tag_prices(), 1)

        item.refresh_from_db()
        self.assertEqual(item.website_regular_price, Decimal("4532.00"))
        self.assertEqual(item.website_sale_price, Decimal("3614.00"))
        self.assertEqual(item.website_price, Decimal("3614.00"))
        self.assertIsNotNone(item.website_price_checked_at)

    def test_explicit_product_link_match_saves_prices(self):
        item = self.item(product_url=BASE + "bristol/")
        store([listing("bristol", regular_price="1275.00")])

        save_set_tag_prices()

        item.refresh_from_db()
        self.assertEqual(item.website_regular_price, Decimal("1275.00"))
        self.assertIsNone(item.website_sale_price)

    def test_ambiguous_or_shared_matches_get_no_price(self):
        first = self.item("Blue", item_number="DUP")
        second = self.item("Red", item_number="DUP")
        third = self.item("Linked A", product_url=BASE + "shared/")
        fourth = self.item("Linked B", product_url=BASE + "shared/")
        store(
            [
                listing("dup", "DUP", regular_price="100.00"),
                listing("shared", regular_price="200.00"),
            ]
        )

        self.assertEqual(save_set_tag_prices(), 0)

        for item in (first, second, third, fourth):
            item.refresh_from_db()
            self.assertIsNone(item.website_regular_price)

    def test_variable_product_gets_no_price(self):
        item = self.item(product_url=BASE + "glider/")
        store([listing("glider", "0099", variant_required=True, regular_price="210.00")])

        save_set_tag_prices()

        item.refresh_from_db()
        self.assertIsNone(item.website_regular_price)

    def test_listing_without_price_keeps_saved_prices(self):
        item = self.item(
            item_number="0007",
            website_regular_price=Decimal("500.00"),
            website_sale_price=Decimal("400.00"),
        )
        store([listing("bristol", "0007")])

        self.assertEqual(save_set_tag_prices(), 0)

        item.refresh_from_db()
        self.assertEqual(item.website_sale_price, Decimal("400.00"))

    def test_sale_ending_clears_sale_price(self):
        item = self.item(
            item_number="0007",
            website_regular_price=Decimal("500.00"),
            website_sale_price=Decimal("400.00"),
        )
        store([listing("bristol", "0007", regular_price="500.00", sale_price=None)])

        save_set_tag_prices()

        item.refresh_from_db()
        self.assertEqual(item.website_regular_price, Decimal("500.00"))
        self.assertIsNone(item.website_sale_price)

    def test_incomplete_website_snapshot_saves_nothing(self):
        item = self.item(item_number="0007")
        store([listing("bristol", "0007", regular_price="500.00")], complete=False)

        self.assertEqual(save_set_tag_prices(), 0)

        item.refresh_from_db()
        self.assertIsNone(item.website_regular_price)

    def test_items_outside_the_audit_get_no_price(self):
        item = self.item(item_number="0007", location="Allentown")
        store([listing("bristol", "0007", regular_price="500.00")])

        save_set_tag_prices()

        item.refresh_from_db()
        self.assertIsNone(item.website_regular_price)


class RefreshSavesSetTagPricesTests(TestCase):
    def fetch(self, source, detail_cache=None):
        if source == "stock":
            return [listing("bristol", "0007", regular_price="500.00", sale_price="450.00")]
        return []

    def test_refresh_and_command_save_prices(self):
        item = SetTagItem.objects.create(
            description="Bristol", location="Marietta", item_number="0007"
        )
        out = StringIO()
        with patch(
            "inventory.services.set_tag_audit_refresh.fetch_page", side_effect=self.fetch
        ):
            call_command("refresh_set_tag_audit", stdout=out)

        item.refresh_from_db()
        self.assertEqual(item.website_sale_price, Decimal("450.00"))
        self.assertIn("Saved website prices on 1 Set Tag items.", out.getvalue())

    def test_price_failure_keeps_the_snapshots(self):
        with (
            patch(
                "inventory.services.set_tag_audit_refresh.fetch_page",
                side_effect=self.fetch,
            ),
            patch(
                "inventory.services.set_tag_prices.save_set_tag_prices",
                side_effect=RuntimeError("boom"),
            ),
        ):
            self.assertIsNone(refresh())

        for name in PAGES:
            self.assertTrue(SetTagAuditSnapshot.objects.get(source=name).data["complete"])


class SetTagListPriceTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_user("tags"))
        self.cheap = SetTagItem.objects.create(
            description="A cheap", website_regular_price=Decimal("300.00")
        )
        self.on_sale = SetTagItem.objects.create(
            description="B on sale",
            website_regular_price=Decimal("2000.00"),
            website_sale_price=Decimal("900.00"),
        )
        self.dear = SetTagItem.objects.create(
            description="C dear", website_regular_price=Decimal("1500.00")
        )
        self.unpriced = SetTagItem.objects.create(description="D unpriced")

    def listed(self, **params):
        response = self.client.get(reverse("set_tag_list"), params)
        self.assertEqual(response.status_code, 200)
        return [item.description for item in response.context["page_obj"]]

    def test_price_range_uses_the_sale_price(self):
        self.assertEqual(
            self.listed(min_price="800", max_price="$1,000"), ["B on sale"]
        )

    def test_sort_by_price_puts_unpriced_items_last(self):
        self.assertEqual(
            self.listed(sort="price_asc"),
            ["A cheap", "B on sale", "C dear", "D unpriced"],
        )
        self.assertEqual(
            self.listed(sort="price_desc"),
            ["C dear", "B on sale", "A cheap", "D unpriced"],
        )

    def test_page_shows_retail_and_sale_columns(self):
        response = self.client.get(reverse("set_tag_list"))
        self.assertContains(response, "$2,000.00")
        self.assertContains(response, "$900.00")
        self.assertContains(response, "<th>Sale</th>", html=False)

    def test_bad_sort_and_price_are_ignored(self):
        self.assertEqual(
            self.listed(sort="nonsense", min_price="abc"),
            ["A cheap", "B on sale", "C dear", "D unpriced"],
        )


class RefreshSetTagAuditJobTests(TestCase):
    def test_job_is_approved_and_reports_prices(self):
        from inventory import tasks
        from maintenance.jobs import APPROVED_JOBS

        self.assertIn("inventory.tasks.refresh_set_tag_audit", APPROVED_JOBS)
        with patch(
            "inventory.services.set_tag_audit_refresh.refresh", return_value=3
        ):
            for name in (*PAGES, "photos"):
                SetTagAuditSnapshot.objects.create(source=name, data={"complete": True})
            message = tasks.refresh_set_tag_audit.run()
        self.assertIn("saved website prices on 3 Set Tag items", message)

    def test_job_fails_when_a_website_page_was_not_checked(self):
        from inventory import tasks

        SetTagAuditSnapshot.objects.create(
            source="stock", data={"complete": False, "error": "Website timed out"}
        )
        with (
            patch("inventory.services.set_tag_audit_refresh.refresh", return_value=0),
            pytest.raises(RuntimeError, match="Website timed out"),
        ):
            tasks.refresh_set_tag_audit.run()

    def test_photo_problem_is_reported_without_failing(self):
        from inventory import tasks

        for name in PAGES:
            SetTagAuditSnapshot.objects.create(source=name, data={"complete": True})
        SetTagAuditSnapshot.objects.create(
            source="photos", data={"complete": False, "error": "No approved Drive roots"}
        )
        with patch("inventory.services.set_tag_audit_refresh.refresh", return_value=2):
            message = tasks.refresh_set_tag_audit.run()
        self.assertIn("saved website prices on 2 Set Tag items", message)
        self.assertIn("No approved Drive roots", message)


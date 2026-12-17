from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from django.utils import timezone
import requests
from inventory.services.set_tag_audit_refresh import (
    STOREFRONT_HEADERS,
    corroborate_sold,
    failure_text,
    fetch_page,
    parse_cards,
)
from inventory.set_tag_audit import PAGES, deduplicate, report

pytestmark = pytest.mark.fast
FIXTURES = Path(__file__).parent / "fixtures" / "set_tag_audit"
URL = "https://www.greenacresoutdoor.com/product/bristol-bar-chat-set/"


def fixture(name):
    return (FIXTURES / name).read_text()


def response(html="", status=200):
    return Mock(text=html, status_code=status)


def audit_row(rows, *, url=URL, quantity=1):
    item = SimpleNamespace(
        pk=1,
        description="Bristol Bar Chat Set",
        item_number="",
        ebms_invoice_number="",
        product_url=url,
        photos_url="",
        quantity_confirmed=True,
        quantity_available=quantity,
        collection_id=None,
        sales=SimpleNamespace(all=lambda: []),
    )
    now = timezone.now()
    snapshots = {
        source: {
            "rows": rows if source == "stock" else [],
            "complete": True,
            "checked_at": now.isoformat(),
        }
        for source in (*PAGES, "photos")
    }
    return report(
        [item], snapshots, now=now, state="sold" if quantity == 0 else "current"
    )["rows"][0]


def test_separate_cards_and_detail_preserve_bristol_conflict_and_provenance():
    stock = parse_cards(fixture("stock-cards.html"), "stock")
    sale = parse_cards(fixture("sale-cards.html"), "sale")
    assert stock[0]["signals"] == sale[0]["signals"] == ["sold"]
    assert "1 in stock" not in stock[0]["evidence"]
    assert stock[1]["signals"] == ["stock"]  # standalone IN STOCK, no number
    assert stock[2]["signals"] == []  # a parent badge proves no variant stock
    assert stock[2]["listing_signals"] == ["stock"]
    with patch(
        "inventory.services.set_tag_audit_refresh.requests.get",
        return_value=response(fixture("bristol-detail.html")),
    ) as get:
        cache = {}
        rows = corroborate_sold(stock, cache) + corroborate_sold(sale, cache)
    get.assert_called_once_with(
        URL, headers=STOREFRONT_HEADERS, timeout=10, allow_redirects=False
    )
    merged = deduplicate(rows)[0]
    assert merged["sources"] == ["sale", "stock"]
    assert merged["signals"] == ["sold", "stock"]
    assert not merged["sold_corroborated"]
    evidence = merged["evidence_by_source"]
    assert len([e for e in evidence if e["sources"] == ["product detail"]]) == 1
    assert any(
        URL in e["text"] and "1 in stock (can be backordered)" in e["text"]
        for e in evidence
    )
    row = audit_row(rows)
    assert "Needs review" in row["buckets"]
    assert "Sold-status mismatch" not in row["buckets"]


@pytest.mark.parametrize(
    "mode", ["failed", "redirect", "unknown", "wrong_canonical", "variable"]
)
def test_unavailable_or_ambiguous_detail_cannot_prove_sold_disagreement(mode):
    rows = parse_cards(fixture("sale-cards.html"), "sale")
    html = fixture("bristol-detail.html")
    if mode == "unknown":
        html = html.replace("SOLD", "").replace(
            "1 in stock (can be backordered)", "Available on backorder"
        )
    elif mode == "wrong_canonical":
        html = html.replace("bristol-bar-chat-set/", "other/")
    elif mode == "variable":
        html = html.replace("product-type-simple", "product-type-variable")
    with patch(
        "inventory.services.set_tag_audit_refresh.requests.get",
        return_value=response(html, 302 if mode == "redirect" else 200),
    ) as get:
        if mode == "failed":
            get.side_effect = OSError("fixture source failure")
        corroborate_sold(rows, {})
    assert get.call_args.kwargs["allow_redirects"] is False
    row = audit_row(rows)
    assert "Needs review" in row["buckets"]
    assert "Sold-status mismatch" not in row["buckets"]
    assert rows[0]["product_detail"]["state"] in ("checked", "unavailable/ambiguous")


def test_only_unambiguous_simple_sold_detail_can_corroborate_sold():
    rows = parse_cards(fixture("sale-cards.html"), "sale")
    html = fixture("bristol-detail.html").replace(
        "1 in stock (can be backordered)", "Out of stock"
    )
    with patch(
        "inventory.services.set_tag_audit_refresh.requests.get",
        return_value=response(html),
    ):
        corroborate_sold(rows, {})
    assert rows[0]["sold_corroborated"]
    assert "Sold-status mismatch" in audit_row(rows)["buckets"]
    # Previously saved card-only snapshots are also unverified until refreshed.
    assert (
        "Sold-status mismatch"
        not in audit_row(parse_cards(fixture("sale-cards.html"), "sale"))["buckets"]
    )


def test_detail_reads_are_bounded_deduped_and_reject_other_hosts_routes_and_variants():
    first = parse_cards(fixture("sale-cards.html"), "sale")[0]
    rows = [
        deepcopy(first),
        deepcopy(first),
        {**first, "url": URL.replace("bristol-bar-chat-set", "second")},
    ]
    with patch(
        "inventory.services.set_tag_audit_refresh.MAX_PRODUCT_DETAIL_READS", 1
    ), patch(
        "inventory.services.set_tag_audit_refresh.requests.get",
        return_value=response(fixture("bristol-detail.html")),
    ) as get:
        corroborate_sold(rows, {})
    assert get.call_count == 1
    assert rows[2]["product_detail"]["state"] == "not checked"
    assert "Needs review" in audit_row(rows)["buckets"]
    unsafe = [
        {**first, "url": url}
        for url in (
            "https://evil.test/product/bristol-bar-chat-set/",
            "http://www.greenacresoutdoor.com/product/bristol-bar-chat-set/",
            "https://www.greenacresoutdoor.com/product/../sale/",
            URL + "?variation_id=1",
        )
    ] + [{**first, "variant_required": True}, {**first, "simple_product": False}]
    with patch("inventory.services.set_tag_audit_refresh.requests.get") as get:
        corroborate_sold(unsafe, {})
    get.assert_not_called()
    assert all(r["status_review"] for r in unsafe)


def test_explicit_page_refresh_corroborates_and_shares_detail_cache_across_pages():
    cache = {}
    with patch(
        "inventory.services.set_tag_audit_refresh.requests.get",
        side_effect=[
            response(fixture("stock-cards.html")),
            response(fixture("bristol-detail.html")),
            response(fixture("sale-cards.html")),
        ],
    ) as get:
        stock = fetch_page("stock", detail_cache=cache)
        sale = fetch_page("sale", detail_cache=cache)
    assert [c.args[0] for c in get.call_args_list] == [
        PAGES["stock"],
        URL,
        PAGES["sale"],
    ]
    assert all(c.kwargs["allow_redirects"] is False for c in get.call_args_list)
    assert all(
        c.kwargs["headers"]["User-Agent"].startswith("Mozilla/")
        for c in get.call_args_list
    )
    assert stock[0]["product_detail"] == sale[0]["product_detail"]
    with patch("requests.get", side_effect=AssertionError("report must never fetch")):
        assert "Needs review" in audit_row(stock + sale)["buckets"]


def test_saved_variable_parent_badge_cannot_establish_variant_availability():
    url = URL + "?attribute_pa_color=blue"
    parent = {
        "url": url,
        "title": "Glider parent",
        "skus": [],
        "sources": ["stock"],
        "signals": ["stock"],
        "variant_required": True,
    }
    row = audit_row([parent], url=url, quantity=0)
    assert "Needs review" in row["buckets"]
    assert "Sold-status mismatch" not in row["buckets"]


def test_failed_page_refresh_keeps_the_status_code():
    blocked = requests.HTTPError(response=SimpleNamespace(status_code=403))
    assert failure_text(blocked) == "HTTPError 403: refresh failed"
    assert failure_text(requests.ConnectionError()) == "ConnectionError: refresh failed"
    assert failure_text(ValueError("No recognized product cards")) == (
        "No recognized product cards"
    )

"""Read retail and sale prices from website product cards, and save them on sheds.

The website is WooCommerce. A product card's ``.price`` element holds either:

* one amount, when the item is not on sale (that amount is the retail price), or
* ``<del>`` with the retail price (shown struck through) followed by ``<ins>``
  with the sale price (shown in red).

Anything else, such as a missing price, a zero price or a range on a product
sold in several variations, gives no price at all rather than a guess.
"""

import re
from decimal import Decimal, InvalidOperation

from django.utils import timezone

AMOUNT_SELECTOR = ".woocommerce-Price-amount"
_NOT_A_NUMBER = re.compile(r"[^\d.]")


def parse_amount(text):
    """Turn ``"$6,795.00"`` into ``Decimal("6795.00")``; ``None`` if not a positive amount."""
    cleaned = _NOT_A_NUMBER.sub("", text or "")
    if not cleaned or cleaned.count(".") > 1:
        return None
    try:
        amount = Decimal(cleaned)
    except InvalidOperation:
        return None
    if amount <= 0:
        return None
    return amount.quantize(Decimal("0.01"))


def _amount_in(node):
    amount = node.select_one(AMOUNT_SELECTOR) if node else None
    return parse_amount(amount.get_text("", strip=True)) if amount else None


def parse_card_prices(card):
    """Return ``(regular_price, sale_price)`` for a product card or product page.

    ``sale_price`` is ``None`` when the item is not on sale. Both are ``None``
    when the card shows no single, readable price.
    """
    price = card.select_one(".price") if card is not None else None
    if price is None:
        return None, None

    struck = price.find("del")
    current = price.find("ins")
    if struck is not None or current is not None:
        regular = _amount_in(struck)
        sale = _amount_in(current)
        if regular is None or sale is None:
            return None, None
        return regular, sale

    amounts = price.select(AMOUNT_SELECTOR)
    if len(amounts) != 1:
        # Ranges ("$500 – $900") and empty price blocks are not one price.
        return None, None
    return parse_amount(amounts[0].get_text("", strip=True)), None


def save_shed_listing_prices(website_data, *, now=None):
    """Save the latest website prices on matching inventory sheds.

    ``website_data`` is the ``{"standard": [...], "clearance": [...]}`` mapping
    the listing scrapers return. Listings whose card showed no price are
    skipped, so a page layout change never wipes stored prices. Returns the
    number of sheds updated.
    """
    from inventory.models import Shed

    from .InventoryInterface import _normalize_alias_map, _resolve_serial
    from .models import SerialAlias

    listings = [
        *(website_data or {}).get("standard", []),
        *(website_data or {}).get("clearance", []),
    ]
    priced = [item for item in listings if item.get("regular_price") is not None]
    if not priced:
        return 0

    sheds = {
        (shed.serial or "").strip().upper(): shed
        for shed in Shed.objects.filter(status=Shed.Status.INVENTORY).only(
            "id",
            "serial",
            "store_id",
            "website_regular_price",
            "website_sale_price",
            "website_price_checked_at",
        )
        if shed.serial
    }
    alias_map = _normalize_alias_map(
        dict(
            SerialAlias.objects.filter(active=True).values_list(
                "photo_serial", "actual_serial"
            )
        )
    )
    inventory_serials = list(sheds)
    checked_at = now or timezone.now()

    changed = {}
    price_changes = {}
    for item in priced:
        serial = _resolve_serial(item.get("serial"), alias_map, inventory_serials)
        shed = sheds.get((serial or "").strip().upper())
        if shed is None:
            continue
        price_changes.setdefault(
            shed.pk,
            {
                "object_id": shed.pk,
                "label": shed.serial,
                "store_id": shed.store_id,
                "old_regular": shed.website_regular_price,
                "old_sale": shed.website_sale_price,
            },
        ).update(new_regular=item["regular_price"], new_sale=item.get("sale_price"))
        shed.website_regular_price = item["regular_price"]
        shed.website_sale_price = item.get("sale_price")
        shed.website_price_checked_at = checked_at
        changed[shed.pk] = shed

    if changed:
        Shed.objects.bulk_update(
            list(changed.values()),
            ["website_regular_price", "website_sale_price", "website_price_checked_at"],
        )
        from digest.price_log import record_price_changes

        record_price_changes("shed", price_changes.values(), changed_at=checked_at)
    return len(changed)


def parse_price_filter(value):
    """Read a price typed into a filter box (``"5000"``, ``"$5,000"``); ``None`` if blank or bad."""
    cleaned = _NOT_A_NUMBER.sub("", str(value or ""))
    if not cleaned or cleaned.count(".") > 1:
        return None
    try:
        amount = Decimal(cleaned)
    except InvalidOperation:
        return None
    return amount if amount >= 0 else None


def filter_by_website_price(
    queryset, *, minimum=None, maximum=None, regular_field, sale_field
):
    """Keep rows whose customer price (sale if any, else retail) is within the range.

    Rows with no website price are left out once either bound is set. Shared by
    every list that stores scraped website prices, so they all filter the same way.
    """
    from django.db.models.functions import Coalesce

    if minimum is None and maximum is None:
        return queryset
    queryset = queryset.annotate(_website_price=Coalesce(sale_field, regular_field))
    queryset = queryset.filter(_website_price__isnull=False)
    if minimum is not None:
        queryset = queryset.filter(_website_price__gte=minimum)
    if maximum is not None:
        queryset = queryset.filter(_website_price__lte=maximum)
    return queryset


PRICE_SORTS = {
    "price_asc": "Website price: low to high",
    "price_desc": "Website price: high to low",
}


def order_by_website_price(queryset, sort, *, regular_field, sale_field, then=("pk",)):
    """Sort by customer price (sale if any, else retail); rows with no price go last.

    ``sort`` is a key of ``PRICE_SORTS``; anything else leaves the order alone.
    """
    from django.db.models import F
    from django.db.models.functions import Coalesce

    if sort not in PRICE_SORTS:
        return queryset
    price = Coalesce(sale_field, regular_field)
    key = (
        F("_sort_price").asc(nulls_last=True)
        if sort == "price_asc"
        else F("_sort_price").desc(nulls_last=True)
    )
    return queryset.annotate(_sort_price=price).order_by(key, *then)

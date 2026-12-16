# file: webtools/InventoryInterface.py
import json
import re
from typing import Any, Dict, Iterable, List, Tuple

import requests
from bs4 import BeautifulSoup
from inventory.models import Shed

from . import webtools_colab
from .listing_prices import parse_card_prices


def _serial_key(value: Any) -> str:
    return (str(value) if value is not None else "").strip().upper()


def _normalize_alias_map(alias_map: Dict[str, str] | None) -> Dict[str, str]:
    normalized: Dict[str, str] = {}
    for photo_serial, actual_serial in (alias_map or {}).items():
        photo_key = _serial_key(photo_serial)
        actual = (str(actual_serial) if actual_serial is not None else "").strip()
        if photo_key and actual:
            normalized[photo_key] = actual.upper()
    return normalized


def _serial_lookup(serials: Iterable[Any] | None) -> Dict[str, str]:
    lookup: Dict[str, str] = {}
    for serial in serials or []:
        raw = (str(serial) if serial is not None else "").strip()
        key = _serial_key(raw)
        if key:
            lookup[key] = raw
    return lookup


def _resolve_serial(
    serial: Any,
    alias_map: Dict[str, str] | None,
    inventory_serials: Iterable[Any] | None = None,
) -> str:
    raw = (str(serial) if serial is not None else "").strip()
    if not raw:
        return ""
    inventory_lookup = _serial_lookup(inventory_serials)
    raw_key = _serial_key(raw)
    if raw_key in inventory_lookup:
        return inventory_lookup[raw_key]
    normalized_alias_map = _normalize_alias_map(alias_map)
    return normalized_alias_map.get(raw_key, raw)


def _parse_size_from_description(desc: str) -> tuple[int, int]:
    """Extract (width, length) from a description like '12x20 Apex Shed'."""
    if not desc:
        return (0, 0)
    m = re.search(r"(\d+)\s*[xX]\s*(\d+)", desc)
    if m:
        return (int(m.group(1)), int(m.group(2)))
    return (0, 0)


def _inv_size_key(inv) -> tuple[int, int]:
    """Return (width, length) as integers for sorting inventory Shed objects."""
    try:
        w = getattr(inv, "width", None)
        ln = getattr(inv, "length", None)
        return (int(w) if w is not None else 0, int(ln) if ln is not None else 0)
    except (TypeError, ValueError):
        return (0, 0)


def compare_shed_lists(
    web_list: Iterable[dict],
    inventory_list: Iterable[Any],
    alias_map: Dict[str, str] | None = None,
) -> Tuple[List[dict], List[Any], List[dict]]:
    """
    Compare website sheds (dicts with 'serial') to inventory sheds (Django objects).

    Alias behavior (photo_serial -> actual_inventory_serial):
      - If a web serial is an alias whose canonical exists in inventory,
        treat it as matched and include it in `inventory_and_web`.
      - Remove the matching inventory item from `inventory_list_only`.
      - Resulting "matched" items stay as web dicts so your templates keep working.

    Returns: (web_list_only, inventory_list_only, inventory_and_web)
    """
    alias_map = _normalize_alias_map(alias_map)

    # Normalize accessors
    def inv_serial(obj: Any) -> str:
        return getattr(obj, "serial", str(obj))

    inventory_list = list(inventory_list)
    inv_serials_list = [inv_serial(i) for i in inventory_list]
    inv_serials_set = {_serial_key(serial) for serial in inv_serials_list}

    def resolve_web_serial(s: str | None) -> str | None:
        return _resolve_serial(s, alias_map, inv_serials_list)

    # Compute resolved web serials once
    resolved_web_serials = [
        resolve_web_serial(w.get("serial")) for w in web_list if w.get("serial")
    ]
    resolved_web_serial_set = {_serial_key(serial) for serial in resolved_web_serials}

    # Matched (Web & Inventory): keep web dicts (preserves fields like img_link/description)
    inventory_and_web: List[dict] = [
        w
        for w in web_list
        if _serial_key(resolve_web_serial(w.get("serial"))) in inv_serials_set
    ]

    # Inventory Only: anything not seen among resolved web serials
    inventory_list_only: List[Any] = [
        i
        for i in inventory_list
        if _serial_key(inv_serial(i)) not in resolved_web_serial_set
    ]

    # Web Only: anything whose resolved serial not present in inventory
    web_list_only: List[dict] = [
        w
        for w in web_list
        if _serial_key(resolve_web_serial(w.get("serial"))) not in inv_serials_set
    ]

    # Sort each section by size (width, then length).
    # Web dicts are sorted by size parsed from the description string;
    # inventory Shed objects are sorted by their actual width/length fields.
    inventory_and_web.sort(
        key=lambda d: _parse_size_from_description(d.get("description", ""))
    )
    web_list_only.sort(key=lambda d: _parse_size_from_description(d.get("description", "")))
    inventory_list_only.sort(key=_inv_size_key)

    return web_list_only, inventory_list_only, inventory_and_web


def get_website_listings():
    # Your colab scraper should already return dicts with keys like:
    # serial, img_link, description, status, title, url (varies by your scraper)
    standard_listings = webtools_colab.run()
    clearance_listings = get_clearance_sheds()
    return {
        "standard": standard_listings,
        "clearance": clearance_listings,
    }


def get_clearance_sheds():
    """
    Scrape clearance sheds. (Note: keeps keys as 'image' to avoid touching existing templates
    that might expect it for the clearance view. The standard listings use 'img_link'.)
    """
    url = "https://www.greenacresoutdoor.com/clearance/"
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/115.0.0.0 Safari/537.36"
        )
    }

    response = requests.get(url, headers=headers)
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")
    shed_cards = soup.select("li.product_cat-clearance-sheds")

    clearance_sheds: List[dict] = []
    for card in shed_cards:
        title_elem = card.select_one("h2.woocommerce-loop-product__title")
        sku_data = card.select_one(".gtm4wp_productdata")
        url_elem = card.select_one("a.woocommerce-LoopProduct-link")
        img_elem = card.select_one("img")
        badge_elem = card.select_one(".container-image-and-badge span")

        if not (title_elem and sku_data and url_elem):
            continue

        product_data = json.loads(sku_data["data-gtm4wp_product_data"])
        sku = product_data.get("sku", "").strip()
        title = title_elem.get_text(strip=True)
        link = url_elem["href"]
        image = img_elem["src"] if img_elem else None

        if "shed" not in title.lower():
            continue

        regular_price, sale_price = parse_card_prices(card)

        clearance_sheds.append(
            {
                "title": title,
                "serial": sku,  # SKU equals serial for clearance items
                "status": badge_elem.get_text(strip=True) if badge_elem else "",
                "url": link,
                "image": image,  # (Different key than standard; used by your clearance template)
                "is_clearance": True,
                "regular_price": regular_price,
                "sale_price": sale_price,
            }
        )

    return clearance_sheds


def get_inventory():
    # Only current inventory items
    return Shed.objects.all().filter(status="inv")

# @markdown Serial numbers with pictures and sold status
import json
import re

import requests
from bs4 import BeautifulSoup

from .listing_prices import parse_card_prices

SERIAL_RE = re.compile(r"LS\d{6}")


def _serial_from_product_data(product_card) -> str | None:
    data_elem = product_card.select_one(".gtm4wp_productdata")
    if not data_elem:
        return None

    raw_data = data_elem.get("data-gtm4wp_product_data")
    if not raw_data:
        return None

    try:
        product_data = json.loads(raw_data)
    except json.JSONDecodeError:
        return None

    sku = (product_data.get("sku") or "").strip()
    if SERIAL_RE.fullmatch(sku):
        return sku
    return None


def _serial_from_image_url(image_url: str) -> str | None:
    match = SERIAL_RE.search(image_url or "")
    if match:
        return match.group()
    return None


def run() -> list:
    """
    :return:
    """
    shed_list = []

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Linux; Android 6.0; Nexus 5 Build/MRA58N) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Mobile Safari/537.36"
        )
    }

    html_doc = requests.get(
        "http://www.greenacresoutdoor.com/in-stock-sheds/", headers=headers
    )
    html_doc.raise_for_status()
    soup = BeautifulSoup(html_doc.content, "html.parser")

    # A badge is optional on WooCommerce product cards.  Scraping the badge
    # container as the top-level item silently omits otherwise-valid listings
    # whenever the website publishes a product without one.
    product_cards = soup.select("li.product")

    for product_card in product_cards:
        image = product_card.select_one("img")
        url_elem = product_card.select_one("a.woocommerce-LoopProduct-link")
        if not image or not url_elem:
            continue

        shed_img_link = image.get("src") or image.get("data-src")
        serial = _serial_from_product_data(product_card) or _serial_from_image_url(
            shed_img_link
        )
        if not serial:
            continue

        badge = product_card.select_one(".container-image-and-badge span")
        description = image.get("alt", "").rstrip(".")
        shed_url = url_elem.get("href")
        regular_price, sale_price = parse_card_prices(product_card)
        this_shed = {
            "serial": serial,
            "description": description,
            "status": badge.get_text(strip=True) if badge else "",
            "img_link": shed_img_link,
            "url": shed_url,
            "regular_price": regular_price,
            "sale_price": sale_price,
        }
        shed_list.append(this_shed)

    sorted_shed_listing = sorted(shed_list, key=lambda k: k["serial"])
    return sorted_shed_listing


if __name__ == "__main__":
    run()


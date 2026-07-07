# @markdown Serial numbers with pictures and sold status
import json
import re

import requests
from bs4 import BeautifulSoup

SERIAL_RE = re.compile(r"LS\d{6}")


def _serial_from_product_data(shed) -> str | None:
    product_card = shed.find_parent("li", class_="product")
    if not product_card:
        return None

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
    soup = BeautifulSoup(html_doc.content, "html.parser")

    sheds = soup.find_all("div", class_="container-image-and-badge")

    for shed in sheds:
        shed_img_link = shed.find("img")["src"]
        badge = shed.find("span").text
        serial = _serial_from_product_data(shed) or _serial_from_image_url(
            shed_img_link
        )
        if not serial:
            continue
        description = shed.find("img")["alt"][0:-1]
        url_elem = shed.find_parent("a", class_="woocommerce-LoopProduct-link")
        shed_url = url_elem["href"] if url_elem else None
        this_shed = {
            "serial": serial,
            "description": description,
            "status": badge,
            "img_link": shed_img_link,
            "url": shed_url,
        }
        shed_list.append(this_shed)

    sorted_shed_listing = sorted(shed_list, key=lambda k: k["serial"])
    return sorted_shed_listing


if __name__ == "__main__":
    run()

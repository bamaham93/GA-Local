from inventory.models import Shed
from . import webtools_colab
import requests
from bs4 import BeautifulSoup
import json
from . import webtools_colab


def compare_shed_lists(web_list, inventory_list, alias_map=None):
    """
    Compare website sheds (dicts with 'serial') to inventory sheds (Django objects).
    - Resolves web serials through alias_map (photo_serial -> actual_serial) if provided.
    - Prefers an explicit .serial on inventory objects; falls back to str(obj).
    - Keeps duplicate web entries in the 'both' bucket (preserves current behavior).
    - O(n + m).

    Returns: (web_list_only, inventory_list_only, inventory_and_web)
    """
    # Normalize inventory serials
    def inv_serial(obj):
        return getattr(obj, "serial", str(obj))

    def resolve_web_serial(s):
        if not s:
            return s
        return alias_map.get(s, s) if alias_map else s

    inventory_list = list(inventory_list)
    inv_serials_list = [inv_serial(i) for i in inventory_list]
    inv_serials_set = set(inv_serials_list)

    # Compute resolved web serials once
    resolved_web_serials = [resolve_web_serial(w.get("serial")) for w in web_list if w.get("serial")]
    resolved_web_serial_set = set(resolved_web_serials)

    # both: preserve duplicates from the web side
    inventory_and_web = [
        w for w in web_list
        if resolve_web_serial(w.get("serial")) in inv_serials_set
    ]

    # inventory only: serials absent from the web entirely (after resolution)
    inventory_list_only = [
        i for i in inventory_list
        if inv_serial(i) not in resolved_web_serial_set
    ]

    # web only: serials absent from inventory entirely (after resolution)
    web_list_only = [
        w for w in web_list
        if resolve_web_serial(w.get("serial")) not in inv_serials_set
    ]

    return web_list_only, inventory_list_only, inventory_and_web




def get_website_listings():
    standard_listings = webtools_colab.run()
    clearance_listings = get_clearance_sheds()

    return {
        "standard": standard_listings,
        "clearance": clearance_listings,
    }


def get_clearance_sheds():
    url = "https://www.greenacresoutdoor.com/clearance/"
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                      '(KHTML, like Gecko) Chrome/115.0.0.0 Safari/537.36'
    }

    response = requests.get(url, headers=headers)
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")
    shed_cards = soup.select('li.product_cat-clearance-sheds')

    clearance_sheds = []

    for card in shed_cards:
        title_elem = card.select_one('h2.woocommerce-loop-product__title')
        sku_data = card.select_one('.gtm4wp_productdata')
        url_elem = card.select_one('a.woocommerce-LoopProduct-link')
        img_elem = card.select_one('img')

        if not (title_elem and sku_data and url_elem):
            continue

        product_data = json.loads(sku_data['data-gtm4wp_product_data'])
        sku = product_data.get('sku', '').strip()
        title = title_elem.get_text(strip=True)
        link = url_elem['href']
        image = img_elem['src'] if img_elem else None

        if "shed" not in title.lower():
            continue

        clearance_sheds.append({
            "title": title,
            "serial": sku,
            "url": link,
            "image": image,
            "is_clearance": True,
        })

    return clearance_sheds


def get_inventory():
    return Shed.objects.all().filter(status='inv')

import logging

from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.db.utils import OperationalError, ProgrammingError
from django.shortcuts import render
from django.views.decorators.cache import cache_page

from inventory.models import Shed

from .InventoryInterface import compare_shed_lists, get_inventory, get_website_listings
from .models import SerialAlias

logger = logging.getLogger(__name__)


@cache_page(60 * 30)  # 30 minutes
@login_required
def webtools_index(request):
    # 1) Website data (from cache, populated by management command)
    website_data = cache.get("website_data")
    if not website_data:
        # Fallback: scrape in real-time if cache is empty
        # NOTE: Consider scheduling 'python manage.py update_website_listings'
        # to avoid blocking HTTP requests
        logger.warning(
            "Website data cache empty, falling back to real-time scraping. "
            "Schedule 'update_website_listings' command to avoid this."
        )
        website_data = get_website_listings()
        cache.set("website_data", website_data, timeout=60 * 5)  # 5 minutes

    # 2) Inventory from DB
    inventory = get_inventory()

    # 3) Build alias map safely
    try:
        # Map: photo_serial -> actual_serial
        alias_map = dict(
            SerialAlias.objects.filter(active=True).values_list(
                "photo_serial", "actual_serial"
            )
        )
    except (OperationalError, ProgrammingError):
        alias_map = {}

    # 4) Compare (alias-aware)
    web_only, inventory_only, inventory_and_web = compare_shed_lists(
        web_list=website_data.get("standard", []),
        inventory_list=inventory,
        alias_map=alias_map,
    )

    # 5) Save website URLs to matched inventory sheds
    _save_website_urls(inventory_and_web, alias_map)

    # 6) Annotate (adds display hint for alias matches)
    def annotate_aliases(items):
        out = []
        for w in items:
            orig = (w.get("serial") or "").strip()
            resolved = alias_map.get(orig, orig)
            if resolved and resolved != orig:
                w = {**w, "photo_serial": orig, "resolved_serial": resolved}
            out.append(w)
        return out

    inventory_and_web = annotate_aliases(inventory_and_web)
    web_only = annotate_aliases(web_only)

    # 7) Clearance comparison
    clearance_and_inventory = []
    clearance_only = []
    inventory_serials = {shed.serial for shed in inventory}

    for shed in website_data.get("clearance", []):
        if shed.get("serial") in inventory_serials:
            clearance_and_inventory.append(shed)
        else:
            clearance_only.append(shed)

    # Save website URLs for clearance matches
    _save_website_urls(clearance_and_inventory, alias_map)

    # 8) Render
    context = {
        "web_only": web_only,
        "inventory_only": inventory_only,
        "inventory_and_web": inventory_and_web,  # ✅ fixed: no stray colon / walrus here
        "clearance_matches": clearance_and_inventory,
        "clearance_unmatched": clearance_only,
    }
    return render(request, "webtools/webtools_index.html", context)


def _save_website_urls(matched_web_items, alias_map):
    """
    For each matched web item, save its URL to the corresponding inventory Shed.
    Only updates sheds whose website_url has changed to avoid unnecessary DB writes.
    """
    for web_item in matched_web_items:
        url = web_item.get("url")
        if not url:
            continue
        web_serial = (web_item.get("serial") or "").strip()
        inventory_serial = alias_map.get(web_serial, web_serial)
        if not inventory_serial:
            continue
        Shed.objects.filter(serial=inventory_serial, status=Shed.Status.INVENTORY).exclude(
            website_url=url
        ).update(website_url=url)


@login_required
def shed_calculations(request):
    """
    Calculates linear, perimeter, and area for sheds.
    (UI lives in the template.)
    """
    return render(request, "webtools/shed_calculations.html", context={})

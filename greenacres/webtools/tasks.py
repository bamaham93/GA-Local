"""Background jobs for Website Tools.

Both are approved in ``maintenance.jobs.APPROVED_JOBS``, so they can be
scheduled in the Django admin and run from the staff "Scheduled jobs" page.
"""

import logging
import os
from datetime import datetime
from datetime import timezone as dt_timezone

from accounts.services import resolve_operational_smtp_sender
from celery import shared_task
from django.core.validators import validate_email
from django.utils import timezone
from inventory.services.operational_email import send_operational_email

from .InventoryInterface import compare_shed_lists, get_inventory, get_website_listings
from .listing_prices import save_shed_listing_prices
from .listings_cache import LISTINGS_REFRESH_TIMEOUT, store_listings
from .management.commands.send_listings_report import _build_listings_report_text
from .models import SerialAlias

logger = logging.getLogger(__name__)


@shared_task(time_limit=120)
def email_listings_report():
    """Send a fresh inventory comparison; never use a process-local cache."""
    recipient = os.getenv("CROSSCUT_LISTINGS_REPORT_RECIPIENT", "").strip()
    if not recipient:
        raise RuntimeError("Scheduled listings report recipient is not configured.")
    validate_email(recipient)
    sender = resolve_operational_smtp_sender(None)
    if not sender["configured"]:
        raise RuntimeError("Scheduled reports require a global SMTP fallback.")

    data = get_website_listings()
    listings = [*data["standard"], *data["clearance"]]
    if not listings:
        raise RuntimeError("No website listings were found; report was not sent.")
    inventory = get_inventory()
    aliases = dict(
        SerialAlias.objects.filter(active=True).values_list(
            "photo_serial", "actual_serial"
        )
    )
    web_only, inventory_only, _ = compare_shed_lists(
        web_list=listings, inventory_list=inventory, alias_map=aliases
    )
    timestamp = timezone.localdate().strftime("%B %d, %Y")
    ok, sent_count, _, _ = send_operational_email(
        subject=f"Weekly Inventory Report - {timestamp}",
        body=_build_listings_report_text(
            web_only, list(inventory_only), len(listings), inventory.count(), timestamp
        ),
        from_email=sender["from_email"],
        recipient=recipient,
        log_label="Scheduled listings report",
        smtp_username=sender["smtp_username"],
        smtp_password=sender["smtp_password"],
    )
    if not ok or not sent_count:
        raise RuntimeError("Scheduled listings report email was not sent.")
    return f"Sent to {recipient}: {len(web_only)} web only, {len(inventory_only)} inventory only."


@shared_task(time_limit=300)
def refresh_website_listings():
    """Scrape the website listings and store them for the web app.

    Only useful when the listings cache is shared with the web app (Redis on
    production, see ``LISTINGS_CACHE_URL``).  With the default per-process
    cache the stored copy is invisible to the web app.
    """
    data = get_website_listings()
    standard = len(data.get("standard", []))
    clearance = len(data.get("clearance", []))
    if not standard and not clearance:
        raise RuntimeError("No website listings were found; nothing was stored.")
    store_listings(data, datetime.now(dt_timezone.utc), LISTINGS_REFRESH_TIMEOUT)
    try:
        priced = save_shed_listing_prices(data)
    except Exception:
        # The stored listings are still good; prices wait for the next refresh.
        logger.exception("Could not save website prices on sheds")
        priced = "no"
    return (
        f"Stored {standard} standard and {clearance} clearance listings; "
        f"saved website prices on {priced} sheds."
    )

# webtools/management/commands/send_listings_report.py

import logging
from datetime import datetime
from urllib.parse import urlencode

from django.conf import settings
from django.core.management.base import BaseCommand
from webtools.InventoryInterface import (
    compare_shed_lists,
    get_inventory,
    get_website_listings,
)
from webtools.listings_cache import get_listings
from webtools.models import SerialAlias

logger = logging.getLogger(__name__)


def _build_listings_report_text(
    web_only, inventory_only, website_count, inventory_count, timestamp
):
    lines = [f"Weekly Inventory vs. Website Report — {timestamp}", ""]

    lines.append(
        f"Summary: {inventory_count} inventory items, {website_count} website listings"
    )
    lines.append(
        f"  Web only: {len(web_only)}  |  Inventory only: {len(inventory_only)}"
    )
    lines.append("")

    lines.append("Sheds Only on Website (not in inventory):")
    if web_only:
        for shed in web_only:
            if isinstance(shed, dict):
                desc = shed.get("description") or shed.get("title") or ""
                serial = shed.get("serial", str(shed))
            else:
                desc = ""
                serial = str(shed)
            lines.append(f"  - {serial}" + (f": {desc}" if desc else ""))
    else:
        lines.append("  None")

    lines.append("")
    lines.append("Sheds Only in Inventory (not on website):")
    if inventory_only:
        for shed in inventory_only:
            serial = getattr(shed, "serial", str(shed))
            lines.append(f"  - {serial}")
    else:
        lines.append("  None")

    return "\n".join(lines)


def build_listings_report_gmail_url(
    web_only, inventory_only, website_count, inventory_count, timestamp
):
    subject = f"Weekly Inventory Report - {timestamp}"
    body = _build_listings_report_text(
        web_only, inventory_only, website_count, inventory_count, timestamp
    )
    params = urlencode(
        {
            "view": "cm",
            "fs": "1",
            "to": settings.SHED_NOTIFICATION_EMAIL,
            "su": subject,
            "body": body,
        }
    )
    return f"https://mail.google.com/mail/?{params}"


class Command(BaseCommand):
    help = (
        "Generate a Gmail compose URL for the weekly inventory vs. website report. "
        "Open the printed URL in a browser to draft and send the report email."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--force",
            action="store_true",
            help="Force URL generation regardless of the day of week",
        )

    def handle(self, *args, **options):
        # Check if today is Sunday (weekday 6) unless force flag is set
        today = datetime.now()
        if not options["force"] and today.weekday() != 6:
            self.stdout.write(
                self.style.WARNING(
                    f"Skipping report - today is {today.strftime('%A')} (not Sunday). "
                    "Use --force to generate anyway."
                )
            )
            return

        self.stdout.write("Fetching website and inventory data...")

        try:
            # Try to get from cache first, otherwise scrape
            website_data, _fetched_at = get_listings()
            if not website_data:
                self.stdout.write("Cache empty, scraping website...")
                website_data = get_website_listings()

            inventory = get_inventory()

            # Build alias map
            try:
                alias_map = dict(
                    SerialAlias.objects.filter(active=True).values_list(
                        "photo_serial", "actual_serial"
                    )
                )
            except Exception:
                alias_map = {}

            website_list = [
                *website_data.get("standard", []),
                *website_data.get("clearance", []),
            ]

            # Compare lists
            web_only, inventory_only, inventory_and_web = compare_shed_lists(
                web_list=website_list,
                inventory_list=inventory,
                alias_map=alias_map,
            )

            timestamp = today.strftime("%B %d, %Y")
            gmail_url = build_listings_report_gmail_url(
                web_only=web_only,
                inventory_only=list(inventory_only),
                website_count=len(website_list),
                inventory_count=inventory.count(),
                timestamp=timestamp,
            )

            self.stdout.write(
                self.style.SUCCESS(
                    f"✓ Report ready: {len(web_only)} web-only, "
                    f"{len(inventory_only)} inventory-only sheds"
                )
            )
            self.stdout.write("Open the following URL to draft the report email:")
            self.stdout.write(gmail_url)
            logger.info(
                f"Listings report Gmail URL generated: {len(web_only)} web-only, "
                f"{len(inventory_only)} inventory-only"
            )

        except Exception as e:
            self.stdout.write(
                self.style.ERROR(f"Failed to generate listings report: {str(e)}")
            )
            logger.error(f"Error generating listings report: {str(e)}", exc_info=True)
            raise

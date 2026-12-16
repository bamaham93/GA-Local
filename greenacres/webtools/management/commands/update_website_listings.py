# webtools/management/commands/update_website_listings.py

import logging
from datetime import datetime, timezone

from django.core.management.base import BaseCommand
from webtools.InventoryInterface import get_website_listings
from webtools.listings_cache import store_listings

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Scrape website listings and update the cache for webtools."

    def add_arguments(self, parser):
        parser.add_argument(
            "--timeout",
            type=int,
            default=300,
            help="Cache timeout in seconds (default: 300 = 5 minutes)",
        )

    def handle(self, *args, **options):
        timeout = options["timeout"]

        self.stdout.write("Fetching website listings...")
        try:
            website_data = get_website_listings()

            standard_count = len(website_data.get("standard", []))
            clearance_count = len(website_data.get("clearance", []))

            store_listings(website_data, datetime.now(timezone.utc), timeout)

            self.stdout.write(
                self.style.SUCCESS(
                    f"Successfully updated cache: {standard_count} standard sheds, "
                    f"{clearance_count} clearance sheds (timeout: {timeout}s)"
                )
            )
            logger.info(
                f"Website listings cache updated: {standard_count} standard, "
                f"{clearance_count} clearance"
            )

        except Exception as e:
            self.stdout.write(
                self.style.ERROR(f"Failed to update website listings: {str(e)}")
            )
            logger.error(
                f"Error updating website listings cache: {str(e)}", exc_info=True
            )
            raise

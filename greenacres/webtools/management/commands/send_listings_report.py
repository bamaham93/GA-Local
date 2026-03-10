# webtools/management/commands/send_listings_report.py

import logging
from datetime import datetime

from django.conf import settings
from django.core.cache import cache
from django.core.mail import EmailMultiAlternatives
from django.core.management.base import BaseCommand
from django.template.loader import render_to_string
from django.utils.html import strip_tags
from webtools.InventoryInterface import (
    compare_shed_lists,
    get_inventory,
    get_website_listings,
)
from webtools.models import SerialAlias

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Send weekly email report with sheds only on website or only in inventory."

    def add_arguments(self, parser):
        parser.add_argument(
            "--force",
            action="store_true",
            help="Force email to be sent regardless of the day of week",
        )

    def handle(self, *args, **options):
        # Check if today is Sunday (weekday 6) unless force flag is set
        today = datetime.now()
        if not options["force"] and today.weekday() != 6:
            self.stdout.write(
                self.style.WARNING(
                    f"Skipping email - today is {today.strftime('%A')} (not Sunday). "
                    "Use --force to send anyway."
                )
            )
            return

        self.stdout.write("Fetching website and inventory data...")

        try:
            # Try to get from cache first, otherwise scrape
            website_data = cache.get("website_data")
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

            # Compare lists
            web_only, inventory_only, inventory_and_web = compare_shed_lists(
                web_list=website_data.get("standard", []),
                inventory_list=inventory,
                alias_map=alias_map,
            )

            # Prepare email context
            context = {
                "web_only": web_only,
                "inventory_only": list(inventory_only),
                "web_only_count": len(web_only),
                "inventory_only_count": len(inventory_only),
                "website_count": len(website_data.get("standard", [])),
                "inventory_count": inventory.count(),
                "timestamp": today.strftime("%B %d, %Y at %I:%M %p"),
                "year": today.year,
            }

            # Render email
            html_content = render_to_string("emails/listings_report.html", context)
            text_content = strip_tags(html_content)

            # Send email
            msg = EmailMultiAlternatives(
                subject=f"Weekly Inventory Report - {today.strftime('%B %d, %Y')}",
                body=text_content,
                from_email=settings.DEFAULT_FROM_EMAIL,
                to=[settings.SHED_NOTIFICATION_EMAIL],
            )
            msg.attach_alternative(html_content, "text/html")
            msg.extra_headers = {"X-PM-Message-Stream": "inventory-reports"}
            msg.send()

            self.stdout.write(
                self.style.SUCCESS(
                    f"✓ Email sent to {settings.SHED_NOTIFICATION_EMAIL}: "
                    f"{len(web_only)} web-only, {len(inventory_only)} inventory-only sheds"
                )
            )
            logger.info(
                f"Listings report email sent: {len(web_only)} web-only, "
                f"{len(inventory_only)} inventory-only"
            )

        except Exception as e:
            self.stdout.write(
                self.style.ERROR(f"Failed to send listings report: {str(e)}")
            )
            logger.error(f"Error sending listings report: {str(e)}", exc_info=True)
            raise

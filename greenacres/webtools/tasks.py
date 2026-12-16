"""Explicit opt-in, database-scheduled reports."""

import os

from accounts.services import resolve_operational_smtp_sender
from celery import shared_task
from django.core.validators import validate_email
from django.utils import timezone
from inventory.services.operational_email import send_operational_email

from .InventoryInterface import compare_shed_lists, get_inventory, get_website_listings
from .management.commands.send_listings_report import _build_listings_report_text
from .models import SerialAlias


@shared_task(queue="crosscut-reports", ignore_result=True, time_limit=120)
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

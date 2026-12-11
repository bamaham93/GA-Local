"""One-time CSV import from the full Marketing Sheet; never synchronizes stock."""

import csv
import re
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from inventory.set_tag_models import SetTagCollection, SetTagItem


def parse_row(row):
    def cell(name):
        return str(row.get(name) or "").strip()

    description = cell("Description")
    if not description:
        if any(str(value or "").strip() for value in row.values()):
            raise ValueError("Missing description")
        return None
    item_number = cell("Item #")
    invoice = cell("EBMS Invoice")
    invoice_match = re.fullmatch(r"Invoice\s*#?\s*(.+)", item_number, re.I)
    if invoice_match:
        invoice = invoice or invoice_match[1].strip()
        item_number = ""
    stock = cell("Stock - Marietta").replace(",", "")
    previously_sold = cell("Location").lower() == "previously sold"
    confirmed = bool(stock) or previously_sold
    if stock and not re.fullmatch(r"\d+", stock):
        raise ValueError("Stock must be a nonnegative whole number")
    quantity = 0 if previously_sold or not stock else int(stock)
    discount = cell("Percentage off")
    percentage = None
    if discount:
        match = re.fullmatch(
            r"(\d+(?:\.\d+)?)\s*(?:%\s*(?:Off Retail)?)?", discount, re.I
        )
        if not match:
            raise ValueError("Invalid discount percentage")
        try:
            percentage = Decimal(match[1])
        except InvalidOperation as exc:
            raise ValueError("Invalid discount percentage") from exc
        if not 0 <= percentage <= 100:
            raise ValueError("Discount must be between 0 and 100")
    return {
        "item_number": item_number,
        "description": description,
        "color": cell("Color"),
        "ebms_po_number": cell("EBMS PO"),
        "ebms_invoice_number": invoice,
        "marketing_link": cell("Website link"),
        "quantity_available": quantity,
        "quantity_confirmed": confirmed,
        "discount_percent": percentage,
        "location": cell("Location"),
        "vendor": cell("Vendor reference"),
        # Bulk stock emails only when depleted; no new digest/scheduler.
        "notification_mode": (
            SetTagItem.NotificationMode.SOLD_OUT
            if quantity > 1
            else SetTagItem.NotificationMode.EVERY_SALE
        ),
    }


class Command(BaseCommand):
    help = (
        "Import Set Tags from a Marketing Sheet CSV without overwriting existing stock."
    )

    def add_arguments(self, parser):
        parser.add_argument("csv_path")
        parser.add_argument("--collection", required=True)
        parser.add_argument("--source-link", default="")
        parser.add_argument("--dry-run", action="store_true")

    @transaction.atomic
    def handle(self, *args, **options):
        try:
            with open(options["csv_path"], newline="", encoding="utf-8-sig") as handle:
                reader = csv.DictReader(handle)
                required = {"Item #", "Description", "Stock - Marietta"}
                if not required.issubset(reader.fieldnames or []):
                    raise CommandError(
                        "CSV must include Item #, Description, and Stock - Marietta headers."
                    )
                rows = list(reader)
            collection, _ = SetTagCollection.objects.get_or_create(
                name=options["collection"],
                defaults={"source_link": options["source_link"]},
            )
            collection.full_clean()
            created = skipped = unknown = 0
            for number, row in enumerate(rows, start=2):
                try:
                    fields = parse_row(row)
                    if fields is None:
                        continue
                    if SetTagItem.objects.filter(
                        collection=collection, source_row=number
                    ).exists():
                        skipped += 1
                        continue
                    item = SetTagItem(
                        collection=collection, source_row=number, **fields
                    )
                    item.full_clean()
                    item.save()
                    created += 1
                    if not item.quantity_confirmed:
                        unknown += 1
                        self.stdout.write(
                            f"Row {number}: needs stock count — {item.description}"
                        )
                except (ValueError, ValidationError) as exc:
                    raise CommandError(f"Row {number}: {exc}") from exc
        except OSError as exc:
            raise CommandError(str(exc)) from exc
        if options["dry_run"]:
            transaction.set_rollback(True)
        prefix = "DRY RUN: " if options["dry_run"] else ""
        self.stdout.write(
            f"{prefix}{created} created, {skipped} skipped, {unknown} need stock counts."
        )

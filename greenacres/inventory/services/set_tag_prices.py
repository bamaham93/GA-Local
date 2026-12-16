"""Save website retail and sale prices on Set Tag items.

Prices come from the Set Tag audit's website snapshots. A price is saved only
on an item that the audit matched to exactly one listing with a confirmed
identity, so a shared product, a missing variant or a listing claimed by two
items never puts the wrong price on an item.
"""

from decimal import Decimal, InvalidOperation

from django.db.models import Q
from django.utils import timezone
from inventory.set_tag_audit import PAGES, report

# Audit flags that mean the matched listing may belong to another item.
UNCONFIRMED_IDENTITY_FLAGS = (
    "Shared product or missing variant; confirm item link",
    "Listing claimed by multiple CrossCut items; confirm identity",
)


def audit_items():
    """The Set Tag items the website and photo audit reconciles."""
    from inventory.set_tag_models import SetTagItem

    # CSV source rows come from the existing Stock - Marietta importer.
    # Location text can be a rack, blank, or Previously Sold on those rows.
    return (
        SetTagItem.objects.filter(
            Q(location__iexact="Marietta") | Q(source_row__isnull=False)
        )
        .select_related("collection")
        .prefetch_related("sales")
    )


def _price(value):
    if value in (None, ""):
        return None
    try:
        amount = Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None
    return amount if amount > 0 else None


def save_set_tag_prices(*, now=None):
    """Copy the latest website prices onto confirmed Set Tag matches.

    Runs only when both website snapshots are complete. A listing with no
    price leaves the item's saved prices alone. Returns the number of items
    updated.
    """
    from inventory.set_tag_models import SetTagAuditSnapshot, SetTagItem

    now = now or timezone.now()
    snapshots = {
        s.source: s.data for s in SetTagAuditSnapshot.objects.filter(source__in=PAGES)
    }
    if not all(snapshots.get(name, {}).get("complete") for name in PAGES):
        return 0
    result = report(audit_items(), snapshots, state="current", now=now)
    changed = []
    price_changes = []
    for row in result["rows"]:
        item, web = row["item"], row["web"]
        if not item or not web or web.get("variant_required"):
            continue
        if any(flag in UNCONFIRMED_IDENTITY_FLAGS for flag in row["flags"]):
            continue
        regular = _price(web.get("regular_price"))
        if regular is None:
            continue
        sale = _price(web.get("sale_price"))
        price_changes.append(
            {
                "object_id": item.pk,
                "label": str(item),
                "store_id": None,
                "old_regular": item.website_regular_price,
                "old_sale": item.website_sale_price,
                "new_regular": regular,
                "new_sale": sale,
            }
        )
        item.website_regular_price = regular
        item.website_sale_price = sale
        item.website_price_checked_at = now
        changed.append(item)
    if changed:
        SetTagItem.objects.bulk_update(
            changed,
            ["website_regular_price", "website_sale_price", "website_price_checked_at"],
        )
        from digest.price_log import record_price_changes

        record_price_changes("set_tag", price_changes, changed_at=now)
    return len(changed)

"""Record website price changes for the digest's price line.

Called by the code that saves website prices.  Logging must never stop a price
from being saved, so every error here is logged and swallowed.
"""

from __future__ import annotations

import logging
from decimal import Decimal, InvalidOperation

logger = logging.getLogger(__name__)


def _amount(value):
    if value in (None, ""):
        return None
    try:
        return Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None


def price_changed(old_regular, old_sale, new_regular, new_sale) -> bool:
    """True when a stored price is replaced by a different one.

    A first price (nothing stored before) is not a change.
    """
    old = (_amount(old_regular), _amount(old_sale))
    if old == (None, None):
        return False
    return old != (_amount(new_regular), _amount(new_sale))


def record_price_changes(kind, changes, *, changed_at) -> int:
    """Save one row per change.

    ``changes`` is an iterable of dicts with ``object_id``, ``label``,
    ``store_id``, ``old_regular``, ``old_sale``, ``new_regular`` and
    ``new_sale``.  Rows that are not real changes are skipped.  Returns the
    number saved.
    """
    try:
        from digest.models import WebsitePriceChange

        rows = [
            WebsitePriceChange(
                kind=kind,
                object_id=change["object_id"],
                label=(change.get("label") or "")[:255],
                store_id=change.get("store_id"),
                old_regular_price=_amount(change["old_regular"]),
                old_sale_price=_amount(change["old_sale"]),
                new_regular_price=_amount(change["new_regular"]),
                new_sale_price=_amount(change["new_sale"]),
                changed_at=changed_at,
            )
            for change in changes
            if price_changed(
                change["old_regular"],
                change["old_sale"],
                change["new_regular"],
                change["new_sale"],
            )
        ]
        if rows:
            WebsitePriceChange.objects.bulk_create(rows)
        return len(rows)
    except Exception:
        logger.exception("Could not record website price changes")
        return 0

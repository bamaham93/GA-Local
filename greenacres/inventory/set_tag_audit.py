"""Deterministic, snapshot-only Set Tag reconciliation. No network in reporting."""

from collections import Counter
from datetime import timedelta
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from django.utils import timezone
from django.utils.dateparse import parse_datetime

BUCKETS = (
    "Missing from CrossCut",
    "Missing from website",
    "Missing photos",
    "Sold-status mismatch",
    "Needs review",
    "Matched",
)
SITE = "www.greenacresoutdoor.com"
PAGES = {
    "stock": f"https://{SITE}/in-stock-poly-furniture/",
    "sale": f"https://{SITE}/sale/",
}


def product_key(url):
    try:
        p = urlsplit(url)
        if (
            p.scheme != "https"
            or p.netloc != SITE
            or not p.path.startswith("/product/")
        ):
            return ""
        # Variant attributes are identity. Never replace them with a parent SKU.
        query = sorted(
            (k, v)
            for k, v in parse_qsl(p.query)
            if k.startswith("attribute_") or k == "variation_id"
        )
        return urlunsplit(
            ("https", SITE, p.path.rstrip("/") + "/", urlencode(query), "")
        )
    except ValueError:
        return ""


def folder_id(url):
    try:
        p = urlsplit(url)
        if p.scheme != "https" or p.netloc != "drive.google.com":
            return ""
        bits = p.path.rstrip("/").split("/")
        return bits[-1] if len(bits) >= 4 and bits[-2] == "folders" else ""
    except ValueError:
        return ""


def fresh(snapshot, now):
    stamp = parse_datetime(snapshot.get("checked_at", ""))
    return bool(
        snapshot.get("complete")
        and stamp
        and timezone.is_aware(stamp)
        and timedelta(0) <= now - stamp <= timedelta(hours=24)
    )


def deduplicate(listings):
    result = {}
    for listing in listings:
        key = product_key(listing.get("url", ""))
        if not key:
            continue
        row = result.setdefault(
            key,
            {
                **listing,
                "url": key,
                "sources": [],
                "signals": [],
                "skus": [],
                "evidence_by_source": [],
                "sold_corroborated": True,
                "status_review": False,
            },
        )
        row["evidence_by_source"].append(
            {"sources": listing.get("sources", []), "text": listing.get("evidence", "")}
        )
        detail = listing.get("product_detail")
        if detail:
            evidence = {
                "sources": ["product detail"],
                "text": f"{detail['url']} at {detail['checked_at']} ({detail['state']}): {detail['text']}",
            }
            if evidence not in row["evidence_by_source"]:
                row["evidence_by_source"].append(evidence)
        row["sold_corroborated"] = row["sold_corroborated"] and (
            "sold" not in listing.get("signals", [])
            or listing.get("sold_corroborated", False)
        )
        row["status_review"] = row["status_review"] or listing.get(
            "status_review", False
        )
        if row.get("regular_price") is None and listing.get("regular_price"):
            # Keep a price from whichever page showed one.
            row["regular_price"] = listing["regular_price"]
            row["sale_price"] = listing.get("sale_price")
        row["sources"] = sorted(set(row["sources"] + listing.get("sources", [])))
        row["signals"] = sorted(set(row["signals"] + listing.get("signals", [])))
        row["skus"] = sorted(set(row["skus"] + listing.get("skus", [])))
        row["variant_required"] = row.get("variant_required", False) or listing.get(
            "variant_required", False
        )
    return list(result.values())


def report(items, snapshots, *, state="current", n=4, unit="weeks", now=None):
    now = now or timezone.now()
    n = max(1, min(int(n), 120))
    if unit == "months":
        # Calendar months, including end-of-month clamping.
        from calendar import monthrange

        month = now.year * 12 + now.month - 1 - n
        year, month = divmod(month, 12)
        cutoff = now.replace(
            year=year, month=month + 1, day=min(now.day, monthrange(year, month + 1)[1])
        )
    else:
        cutoff = now - timedelta(weeks=n)
    listings = deduplicate(
        [r for name in PAGES for r in snapshots.get(name, {}).get("rows", [])]
    )
    folders = {r["id"]: r for r in snapshots.get("photos", {}).get("rows", [])}
    web_ok = all(fresh(snapshots.get(name, {}), now) for name in PAGES)
    photo_ok = fresh(snapshots.get("photos", {}), now)
    items = list(items)
    sku_counts = Counter(i.item_number for i in items if i.item_number)
    invoice_counts = Counter(
        i.ebms_invoice_number for i in items if i.ebms_invoice_number
    )
    links = Counter(
        product_key(i.product_url) for i in items if product_key(i.product_url)
    )
    used_web, used_photos, rows, claims = set(), set(), [], {}
    for item in items:
        reasons, flags, review_listings = [], [], []
        explicit = product_key(item.product_url)
        if item.product_url and not explicit:
            flags.append("Unsupported product link; unverified")
        candidates = [r for r in listings if explicit and r["url"] == explicit]
        reason = "Explicit product/variant link"
        if explicit and not candidates:
            parent = explicit.split("?")[0]
            if any(r["url"].split("?")[0] == parent for r in listings):
                flags.append("Variant identity not verified by snapshot")
                review_listings = [
                    r for r in listings if r["url"].split("?")[0] == parent
                ]
                used_web.update(r["url"] for r in review_listings)
        # A specified link never silently falls back to another SKU match.
        if not item.product_url:
            potential = [
                r
                for r in listings
                if item.item_number
                and (
                    item.item_number in r["skus"]
                    or item.item_number == r.get("parent_sku")
                )
            ]
            if potential and (
                sku_counts[item.item_number] > 1
                or any(r.get("variant_required") for r in potential)
            ):
                flags.append(
                    "Ambiguous SKU or missing variant; confirm product/variant link"
                )
                used_web.update(r["url"] for r in potential)
                review_listings = potential
            candidates = [
                r
                for r in listings
                if item.item_number
                and item.item_number in r["skus"]
                and sku_counts[item.item_number] == 1
                and not r.get("variant_required")
            ]
            reason = "Unique exact set SKU"
            invoice_candidates = [
                r
                for r in listings
                if item.ebms_invoice_number
                and r.get("verified_invoice") == item.ebms_invoice_number
            ]
            if invoice_candidates and invoice_counts[item.ebms_invoice_number] > 1:
                flags.append("Ambiguous invoice; confirm product/variant link")
                review_listings = invoice_candidates
                used_web.update(r["url"] for r in invoice_candidates)
            if (
                not candidates
                and item.ebms_invoice_number
                and invoice_counts[item.ebms_invoice_number] == 1
            ):
                candidates = [
                    r
                    for r in listings
                    if r.get("verified_invoice") == item.ebms_invoice_number
                    and not r.get("variant_required")
                ]
                reason = "Verified invoice"
        web = candidates[0] if len(candidates) == 1 else None
        used_web.update(r["url"] for r in candidates)
        for candidate in candidates + review_listings:
            claims.setdefault(candidate["url"], set()).add(item.pk)
        if web:
            reasons.append(reason)
            identity_verified = not (
                links[explicit] > 1
                or (web.get("variant_required") and not urlsplit(explicit).query)
            )
            if not identity_verified:
                flags.append("Shared product or missing variant; confirm item link")
            signals = set(web["signals"])
            status_verified = (
                not web.get("variant_required")
                and not web.get("status_review")
                and (signals != {"sold"} or web.get("sold_corroborated"))
            )
            if not status_verified:
                flags.append(
                    "Product detail unavailable or ambiguous; sold status unverified"
                )
            if signals not in ({"sold"}, {"stock"}):
                flags.append("Unknown or conflicting website stock evidence")
            elif (
                web_ok
                and identity_verified
                and status_verified
                and item.quantity_confirmed
                and ((item.quantity_available == 0) != (signals == {"sold"}))
            ):
                flags.append("Sold-status mismatch")
        elif candidates:
            review_listings = candidates
            flags.append("Ambiguous website identity")
        elif (
            item.quantity_confirmed and item.quantity_available and web_ok and not flags
        ):
            flags.append("Missing from website")
        if not web_ok:
            flags.append("Website stale/not checked; absence suppressed")
        fid = folder_id(item.photos_url)
        folder = folders.get(fid) if fid else None
        photo_state = "unverified" if item.photos_url else "missing link"
        if not item.photos_url:
            matches = [
                f
                for f in folders.values()
                if (
                    not f.get("collection_ids")
                    or None in f["collection_ids"]
                    or item.collection_id in f["collection_ids"]
                )
                and (
                    (
                        item.item_number
                        and sku_counts[item.item_number] == 1
                        and f.get("verified_sku") == item.item_number
                    )
                    or (
                        item.ebms_invoice_number
                        and invoice_counts[item.ebms_invoice_number] == 1
                        and f.get("verified_invoice") == item.ebms_invoice_number
                    )
                )
            ]
            used_photos.update(f["id"] for f in matches)
            if len(matches) == 1:
                folder = matches[0]
                photo_state = "existing unlinked folder"
                reasons.append("Verified photo SKU/invoice")
            elif matches:
                photo_state = "ambiguous folders"
        if folder:
            used_photos.add(folder["id"])
            photo_state = (
                folder.get("state", "unverified")
                if fid
                else photo_state + "; " + folder.get("state", "unverified")
            )
            if fid:
                reasons.append("Linked Drive folder ID")
        elif fid:
            photo_state = (
                "linked missing from scanned roots"
                if photo_ok and fid in snapshots.get("photos", {}).get("known_ids", [])
                else "linked inaccessible/unverified"
            )
        if not photo_ok:
            flags.append("Photos stale/not checked; absence suppressed")
        elif photo_state in (
            "missing link",
            "linked missing from scanned roots",
            "empty",
        ) or photo_state.startswith("existing unlinked"):
            flags.append("Missing photos")
        if "unverified" in photo_state or "ambiguous" in photo_state:
            flags.append("Photo identity unverified")
        if folder and folder.get("state") in ("inaccessible", "unverified"):
            flags.append("Photo folder inaccessible/unverified")
        if item.photos_url and not fid:
            flags.append("Unsupported photo host; unverified")
        if not item.quantity_confirmed:
            flags.append("Unconfirmed CrossCut count")
        events = list(item.sales.all())
        recent = [s for s in events if cutoff <= s.sold_at <= now]
        # Claim source rows across the full inventory before applying display filters.
        include = (
            (
                state == "current"
                and (item.quantity_available > 0 or not item.quantity_confirmed)
            )
            or (
                state == "sold"
                and item.quantity_confirmed
                and item.quantity_available == 0
            )
            or (state == "recent" and bool(recent))
        )
        if not include:
            continue
        event_rows = recent if state == "recent" else events
        sales = [
            f"{s.sold_at.isoformat()} — {'Depletion' if s.remaining_quantity == 0 else 'Partial'}: {s.quantity}; {s.remaining_quantity} remaining"
            for s in event_rows
        ]
        if item.quantity_confirmed and item.quantity_available == 0 and not events:
            sales.append("Legacy sold-out; date unknown")
        buckets = [b for b in BUCKETS[:-2] if b in flags]
        if any(f not in BUCKETS for f in flags):
            buckets.append("Needs review")
        rows.append(
            dict(
                item=item,
                title=item.description,
                web=web,
                folder=folder,
                photo_state=photo_state,
                reasons=reasons,
                flags=flags,
                buckets=buckets or ["Matched"],
                sales=sales,
                review_listings=review_listings,
            )
        )
    if state == "current":
        for listing in listings:
            if listing["url"] not in used_web:
                rows.append(
                    dict(
                        item=None,
                        title=listing.get("title", listing["url"]),
                        web=listing,
                        folder=None,
                        photo_state="unverified",
                        reasons=[],
                        flags=["No confirmed CrossCut identity"],
                        buckets=(["Missing from CrossCut"] if web_ok else [])
                        + (
                            ["Needs review"]
                            if not web_ok
                            or set(listing["signals"]) not in ({"stock"}, {"sold"})
                            or listing.get("variant_required")
                            or listing.get("status_review")
                            or (
                                set(listing["signals"]) == {"sold"}
                                and not listing.get("sold_corroborated")
                            )
                            else []
                        ),
                        sales=[],
                    )
                )
        for fid, folder in folders.items():
            if fid not in used_photos and not folder.get("is_root"):
                rows.append(
                    dict(
                        item=None,
                        title=folder.get("name", fid),
                        web=None,
                        folder=folder,
                        photo_state=folder.get("state", "unverified"),
                        reasons=[],
                        flags=["Unlinked photo folder; confirm CrossCut identity"],
                        buckets=["Needs review"],
                        sales=[],
                    )
                )
    # Resolve ownership across every item, before display-filter consequences.
    # Explicit URL, exact SKU and invoice claims all count equally here.
    for row in rows:
        if row["item"] and row["web"] and len(claims.get(row["web"]["url"], ())) > 1:
            row["flags"] = [f for f in row["flags"] if f != "Sold-status mismatch"]
            row["flags"].append(
                "Listing claimed by multiple CrossCut items; confirm identity"
            )
            row["buckets"] = [
                b
                for b in row["buckets"]
                if b not in ("Matched", "Sold-status mismatch", "Needs review")
            ] + ["Needs review"]
    rows.sort(key=lambda r: (r["title"].casefold(), r["item"].pk if r["item"] else 0))
    return {
        "rows": rows,
        "counts": [(b, sum(b in r["buckets"] for r in rows)) for b in BUCKETS],
        "sources": [
            (
                name,
                {
                    **snapshots.get(name, {}),
                    "fresh": fresh(snapshots.get(name, {}), now),
                },
            )
            for name in (*PAGES, "photos")
        ],
        "state": state,
        "n": n,
        "unit": unit,
        "as_of": now,
    }

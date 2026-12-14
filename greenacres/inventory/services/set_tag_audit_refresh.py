"""Explicit refresh only. Fixed storefront URLs and scoped Drive metadata reads."""

import re

import requests
from bs4 import BeautifulSoup
from django.conf import settings
from django.utils import timezone
from django.utils.module_loading import import_string
from inventory.set_tag_audit import PAGES, product_key

DRIVE_SCOPE = "https://www.googleapis.com/auth/drive.metadata.readonly"
FOLDER = "application/vnd.google-apps.folder"


def parse_cards(html, source):
    soup = BeautifulSoup(html, "html.parser")
    cards = soup.select("li.product")
    # A layout change must not become a successful empty inventory snapshot.
    if not cards:
        raise ValueError("No recognized product cards; completeness unverified")
    rows = []
    for card in cards:
        link = next((a for a in card.select("a[href]") if product_key(a["href"])), None)
        if not link:
            continue
        # Sale also has non-furniture cards. Require explicit category metadata.
        classes = " ".join(card.get("class", []))
        if not re.search(
            r"product_cat-[\w-]*(?:furniture|poly|berlin|breezesta|dining|adirondack)",
            classes,
            re.I,
        ):
            if not re.search(
                r"product_cat-[\w-]*(?:shed|shade|gazebo|pergola|pavilion|catalog)",
                classes,
                re.I,
            ):
                raise ValueError(
                    "Unclassified product card; furniture coverage unverified"
                )
            continue
        title = card.select_one(".woocommerce-loop-product__title")
        text = card.get_text(" ", strip=True)
        signals = []
        if re.search(
            r"\bsold(?:\s+out)?\b|\bout of stock\b", text, re.I
        ) or "outofstock" in card.get("class", []):
            signals.append("sold")
        # Only numeric stock evidence counts; discounts and orderability do not.
        if re.search(r"\b[1-9][0-9]*\s+in stock\b", text, re.I):
            signals.append("stock")
        sku_node = card.select_one("[data-product_sku]")
        sku = card.get("data-product_sku", "") or (
            sku_node.get("data-product_sku", "") if sku_node else ""
        )
        variable = "product-type-variable" in card.get("class", [])
        rows.append(
            {
                "url": product_key(link["href"]),
                "title": (
                    title.get_text(" ", strip=True)
                    if title
                    else link.get_text(" ", strip=True)
                ),
                "sources": [source],
                "signals": signals,
                "skus": [sku] if sku and not variable else [],
                "variant_required": variable,
                "parent_sku": sku if variable else "",
                "evidence": text[:1500],
            }
        )
    if not rows:
        raise ValueError(
            "No explicitly classified furniture cards; completeness unverified"
        )
    if soup.select(".woocommerce-pagination .next"):
        raise ValueError("Website pagination present; completeness unverified")
    return rows


def fetch_page(source):
    response = requests.get(PAGES[source], timeout=30, allow_redirects=False)
    response.raise_for_status()
    if response.status_code != 200:
        raise ValueError("Unexpected storefront response")
    return parse_cards(response.text, source)


class DriveMetadata:
    def __init__(self):
        provider = getattr(settings, "CROSSCUT_AUDIT_DRIVE_TOKEN_PROVIDER", "")
        if not provider:
            raise ValueError("CrossCut scoped Drive runtime credentials not configured")
        credential = import_string(provider)()
        if set(credential.get("scopes", [])) != {DRIVE_SCOPE}:
            raise ValueError("Drive credential must grant metadata.readonly only")
        self.token = credential["access_token"]

    def _get(self, path, params):
        response = requests.get(
            "https://www.googleapis.com/drive/v3/" + path,
            params=params,
            headers={"Authorization": "Bearer " + self.token},
            timeout=30,
            allow_redirects=False,
        )
        if response.status_code == 404:
            # Drive masks access failures as 404, so it is never proof of absence.
            raise ValueError("Drive folder inaccessible or missing (unverified)")
        response.raise_for_status()
        if response.status_code != 200:
            raise ValueError("Unexpected Drive response")
        return response.json()

    def folder(self, fid):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", fid):
            raise ValueError("Invalid configured folder ID")
        return self._get(
            "files/" + fid,
            {
                "fields": "id,name,mimeType,trashed,appProperties",
                "supportsAllDrives": "true",
            },
        )

    def children(self, fid):
        token, seen, rows = None, set(), []
        while True:
            params = {
                "q": f"'{fid}' in parents and trashed = false",
                "fields": "nextPageToken,incompleteSearch,files(id,name,mimeType,appProperties)",
                "pageSize": 1000,
                "supportsAllDrives": "true",
                "includeItemsFromAllDrives": "true",
            }
            if token:
                params["pageToken"] = token
            page = self._get("files", params)
            if page.get("incompleteSearch"):
                raise ValueError("Drive incompleteSearch; absence unverified")
            rows.extend(page.get("files", []))
            token = page.get("nextPageToken")
            if not token:
                return rows
            if token in seen:
                raise ValueError("Repeated Drive continuation token")
            seen.add(token)


def scan_roots(roots, drive):
    """Walk all approved roots once per folder ID, including overlapping roots."""
    queue, visited, rows, errors, fetched = [], set(), {}, [], {}
    root_ids = {root.folder_id for root in roots}
    for root in roots:
        try:
            metadata = drive.folder(root.folder_id)
            if metadata.get("trashed") or metadata.get("mimeType") != FOLDER:
                raise ValueError("Configured root is not an accessible folder")
            queue.append((metadata, root.collection_id))
        except Exception:
            errors.append(f"Root {root.pk}: inaccessible/unverified")
    while queue:
        folder, collection_id = queue.pop(0)
        fid = folder["id"]
        if (fid, collection_id) in visited:
            continue
        visited.add((fid, collection_id))
        props = folder.get("appProperties", {})
        row = rows.setdefault(
            fid,
            {
                "id": fid,
                "name": folder.get("name", fid),
                "collection_ids": [],
                "url": "https://drive.google.com/drive/folders/" + fid,
                "verified_sku": props.get("crosscutVerifiedSetSKU", ""),
                "verified_invoice": props.get("crosscutVerifiedInvoice", ""),
                "state": "unverified",
                "is_root": fid in root_ids,
            },
        )
        if collection_id not in row["collection_ids"]:
            row["collection_ids"].append(collection_id)
        if fid not in fetched:
            try:
                fetched[fid] = drive.children(fid)
                row["state"] = "present" if fetched[fid] else "empty"
            except Exception:
                fetched[fid] = []
                row["state"] = "inaccessible"
                errors.append(f"Folder {fid}: incomplete/inaccessible")
        queue.extend(
            (child, collection_id)
            for child in fetched[fid]
            if child.get("mimeType") == FOLDER
        )
    return list(rows.values()), errors


def root_scope():
    from inventory.set_tag_models import SetTagPhotoRoot

    return list(
        SetTagPhotoRoot.objects.filter(active=True)
        .order_by("pk")
        .values_list("folder_id", "collection_id")
    )


def refresh():
    from inventory.set_tag_models import SetTagAuditSnapshot, SetTagPhotoRoot

    def save(source, loader):
        snapshot, _ = SetTagAuditSnapshot.objects.get_or_create(source=source)
        attempted = timezone.now().isoformat()
        scope_before = root_scope() if source == "photos" else None
        try:
            rows, errors = loader()
            if source == "photos" and root_scope() != scope_before:
                raise ValueError("Approved root scope changed during scan")
            if errors:
                raise ValueError("; ".join(errors))
        except Exception as exc:
            snapshot.data = {
                **snapshot.data,
                "complete": False,
                "attempted_at": attempted,
                "error": (
                    str(exc)[:1000]
                    if isinstance(exc, ValueError)
                    else type(exc).__name__ + ": refresh failed"
                ),
            }
        else:
            if source == "photos" and snapshot.data.get("root_scope") != [
                list(r) for r in root_scope()
            ]:
                snapshot.data = {}
            known_ids = sorted(
                set(snapshot.data.get("known_ids", []))
                | {r["id"] for r in snapshot.data.get("rows", []) if "id" in r}
            )
            snapshot.data = {
                "known_ids": known_ids,
                "rows": rows,
                "complete": True,
                "checked_at": attempted,
                "attempted_at": attempted,
                "error": "",
            }
        if source == "photos" and snapshot.data.get("complete"):
            snapshot.data["root_scope"] = [list(r) for r in root_scope()]
        snapshot.save(update_fields=["data"])

    for source in PAGES:
        save(source, lambda source=source: (fetch_page(source), []))

    def photos():
        roots = list(SetTagPhotoRoot.objects.filter(active=True).order_by("pk"))
        if not roots:
            raise ValueError("No approved Drive roots configured")
        return scan_roots(roots, DriveMetadata())

    save("photos", photos)

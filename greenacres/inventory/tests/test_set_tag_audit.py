from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from inventory.services.set_tag_audit_refresh import (
    FOLDER,
    DriveMetadata,
    parse_cards,
    refresh,
    scan_roots,
)
from inventory.set_tag_audit import PAGES, deduplicate, folder_id, product_key, report
from inventory.set_tag_models import (
    SetTagAuditSnapshot,
    SetTagItem,
    SetTagPhotoRoot,
    SetTagSale,
)

pytestmark = pytest.mark.fast
BASE = "https://www.greenacresoutdoor.com/product/"


def listing(slug, sku="", signals=None, **extra):
    return {
        "url": BASE + slug + "/",
        "title": slug,
        "skus": [sku] if sku else [],
        "signals": signals or ["stock"],
        "sources": ["stock"],
        **extra,
    }


def snapshots(rows=(), folders=(), now=None):
    stamp = (now or timezone.now()).isoformat()
    return {
        name: {
            "rows": (
                list(rows)
                if name == "stock"
                else list(folders) if name == "photos" else []
            ),
            "complete": True,
            "checked_at": stamp,
        }
        for name in (*PAGES, "photos")
    }


class AuditTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("audit", is_staff=True)
        self.client.force_login(self.user)

    def item(self, title="Bristol Counter", **kwargs):
        return SetTagItem.objects.create(
            description=title, location="Marietta", **kwargs
        )

    def run_report(self, data, **kwargs):
        return report(SetTagItem.objects.prefetch_related("sales"), data, **kwargs)

    def test_named_fixtures_do_not_match_titles_parent_variants_or_components(self):
        counter = self.item(
            item_number="0007+0008", product_url=BASE + "bristol-counter/"
        )
        self.item("Bristol Dining", item_number="0007")
        self.item("Comfo-Back Single Glider", item_number="0099", color="Blue")
        self.item("Bristol Bar Chat", product_url=BASE + "bristol-bar-chat/")
        rows = [
            listing("bristol-counter", "0007+0008"),
            listing("bristol-dining", "0007"),
            listing("comfo-back-single-glider", "0099", variant_required=True),
            listing("bristol-bar-chat", signals=["sold", "stock"]),
        ]
        data = self.run_report(snapshots(rows))
        by_title = {r["title"]: r for r in data["rows"] if r["item"]}
        self.assertEqual(
            by_title[counter.description]["web"]["url"], counter.product_url
        )
        self.assertIsNone(by_title["Comfo-Back Single Glider"]["web"])
        self.assertIn("Needs review", by_title["Comfo-Back Single Glider"]["buckets"])
        self.assertIn("Needs review", by_title["Bristol Bar Chat"]["buckets"])
        # Exact identifiers keep leading zeros and compound set boundaries.
        self.assertNotEqual("0007+0008", "0007")
        self.assertNotEqual("0007", "7")

    def test_both_pages_preserve_status_and_provenance(self):
        rows = deduplicate(
            [
                listing("chair", "001"),
                listing(
                    "chair", "001", signals=["sold"], sources=["sale"], evidence="SOLD"
                ),
            ]
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["sources"], ["sale", "stock"])
        self.assertEqual(rows[0]["signals"], ["sold", "stock"])
        self.assertEqual(len(rows[0]["evidence_by_source"]), 2)

    def test_discrepancy_buckets_and_sold_removed_expected(self):
        self.item("Active sold online", product_url=BASE + "sold/")
        self.item(
            "Sold active online", product_url=BASE + "active/", quantity_available=0
        )
        self.item("Sold removed", quantity_available=0)
        self.item("CrossCut only")
        data = snapshots(
            [
                listing("sold", signals=["sold"]),
                listing("active"),
                listing("website-only"),
            ]
        )
        current = self.run_report(data)
        self.assertIn(
            "Sold-status mismatch",
            next(r for r in current["rows"] if r["title"] == "Active sold online")[
                "buckets"
            ],
        )
        self.assertIn(
            "Missing from CrossCut",
            next(r for r in current["rows"] if r["title"] == "website-only")["buckets"],
        )
        self.assertIn(
            "Missing from website",
            next(r for r in current["rows"] if r["title"] == "CrossCut only")[
                "buckets"
            ],
        )
        sold = self.run_report(data, state="sold")
        removed = next(r for r in sold["rows"] if r["title"] == "Sold removed")
        self.assertNotIn("Missing from website", removed["buckets"])
        self.assertIn(
            "Sold-status mismatch",
            next(r for r in sold["rows"] if r["title"] == "Sold active online")[
                "buckets"
            ],
        )
        self.assertIn("Legacy sold-out", removed["sales"][0])

    def test_failure_stale_unknown_and_partial_suppress_absence(self):
        self.item(quantity_confirmed=False)
        for change in (
            {"complete": False},
            {"checked_at": (timezone.now() - timedelta(days=2)).isoformat()},
            {},
        ):
            data = snapshots([listing("web-only")])
            for name in data:
                data[name].update(change)
            if not change:
                data = {}
            result = self.run_report(data)
            if change:
                self.assertEqual(dict(result["counts"])["Missing from CrossCut"], 0)
            row = next(r for r in result["rows"] if r["item"])
            self.assertNotIn("Missing from website", row["buckets"])
            self.assertIn("Needs review", row["buckets"])

    def test_photo_states_and_unsupported_hosts(self):
        self.item("Unlinked", item_number="001")
        self.item("Empty", photos_url="https://drive.google.com/drive/folders/empty")
        self.item(
            "Restricted", photos_url="https://drive.google.com/drive/folders/restricted"
        )
        self.item(
            "Missing", photos_url="https://drive.google.com/drive/folders/missing"
        )
        self.item("Outside", photos_url="https://example.com/folder")
        folders = [
            {
                "id": "unlinked",
                "name": "renamed",
                "verified_sku": "001",
                "state": "present",
            },
            {"id": "empty", "state": "empty"},
            {"id": "restricted", "state": "inaccessible"},
            {"id": "orphan", "state": "present"},
        ]
        data = snapshots(folders=folders)
        data["photos"]["known_ids"] = ["missing"]
        result = self.run_report(data)
        rows = {r["title"]: r for r in result["rows"] if r["item"]}
        self.assertTrue(rows["Unlinked"]["photo_state"].startswith("existing unlinked"))
        self.assertEqual(rows["Empty"]["photo_state"], "empty")
        self.assertEqual(rows["Restricted"]["photo_state"], "inaccessible")
        self.assertEqual(
            rows["Missing"]["photo_state"], "linked missing from scanned roots"
        )
        self.assertEqual(rows["Outside"]["photo_state"], "unverified")
        self.assertTrue(any(r["title"] == "orphan" for r in result["rows"]))
        self.assertEqual(folder_id("https://evil.test/drive/folders/abc"), "")
        self.assertEqual(product_key("https://evil.test/product/a"), "")

    def test_sale_times_partial_depletion_boundaries_and_legacy(self):
        now = timezone.now()
        item = self.item(quantity_available=0)
        self.item("Legacy", quantity_available=0)
        for stamp, remaining in (
            (now - timedelta(weeks=4), 1),
            (now, 0),
            (now - timedelta(weeks=4, seconds=1), 3),
        ):
            sale = SetTagSale.objects.create(
                item=item, quantity=1, remaining_quantity=remaining
            )
            SetTagSale.objects.filter(pk=sale.pk).update(sold_at=stamp)
        data = self.run_report(snapshots(now=now), state="recent", now=now)
        self.assertEqual(len(data["rows"]), 1)
        self.assertEqual(len(data["rows"][0]["sales"]), 2)
        self.assertIn("Partial", data["rows"][0]["sales"][1])
        self.assertIn("Depletion", data["rows"][0]["sales"][0])
        self.assertEqual(
            len(self.run_report(snapshots(now=now), state="sold", now=now)["rows"]), 2
        )

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_staff_entry_pdf_shared_pipeline_and_no_side_effects(self):
        item = self.item(item_number="001")
        for source, data in snapshots([listing("chair", "001")]).items():
            SetTagAuditSnapshot.objects.create(source=source, data=data)
        with patch(
            "requests.get", side_effect=AssertionError("GET must not fetch")
        ), patch(
            "inventory.set_tag_views.record_sale",
            side_effect=AssertionError("GET must not sell"),
        ), patch(
            "inventory.services.set_tags.send_sale_notification",
            side_effect=AssertionError("GET must not mail"),
        ):
            self.assertContains(
                self.client.get(reverse("set_tag_list")), "Website &amp; photo audit"
            )
            response = self.client.get(reverse("set_tag_audit"))
            self.assertContains(response, "Mark sold")
            self.assertContains(response, reverse("set_tag_edit", args=[item.pk]))
            with patch(
                "inventory.set_tag_audit_views.build_report",
                wraps=__import__(
                    "inventory.set_tag_audit_views", fromlist=["build_report"]
                ).build_report,
            ) as build:
                pdf = self.client.get(
                    reverse("set_tag_audit_pdf") + "?state=recent&n=2&unit=months"
                )
                self.assertEqual(pdf.status_code, 200)
                self.assertTrue(pdf.content.startswith(b"%PDF"))
                self.assertEqual(build.call_args.args[0].GET["unit"], "months")
        item.refresh_from_db()
        self.assertEqual(item.quantity_available, 1)
        self.assertFalse(item.sales.exists())
        self.user.is_staff = False
        self.user.save()
        self.assertEqual(self.client.get(reverse("set_tag_audit")).status_code, 403)
        self.assertEqual(self.client.get(reverse("set_tag_audit_pdf")).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("set_tag_audit")).status_code, 302)

    def test_refresh_keeps_last_known_failure_and_never_writes_item_links(self):
        item = self.item()
        SetTagAuditSnapshot.objects.create(
            source="stock", data=snapshots([listing("old")])["stock"]
        )
        with patch(
            "inventory.services.set_tag_audit_refresh.fetch_page",
            side_effect=ValueError("source failed"),
        ):
            refresh()
        stored = SetTagAuditSnapshot.objects.get(source="stock").data
        self.assertFalse(stored["complete"])
        self.assertEqual(stored["rows"][0]["title"], "old")
        self.assertIn("source failed", stored["error"])
        item.refresh_from_db()
        self.assertEqual(item.product_url, "")
        self.assertFalse(item.sales.exists())

    def test_real_identifier_boundaries_and_ambiguous_exact_skus(self):
        self.item("Leading zero", item_number="0001")
        self.item("Compound", item_number="001+002")
        self.item("Shared blue", item_number="DUP")
        self.item("Shared red", item_number="DUP")
        self.item("Verified invoice", ebms_invoice_number="00099")
        data = self.run_report(
            snapshots(
                [
                    listing("trimmed", "1"),
                    listing("component", "001"),
                    listing("shared", "DUP"),
                    listing("invoice", verified_invoice="00099"),
                ]
            )
        )
        rows = {r["title"]: r for r in data["rows"] if r["item"]}
        for title in ("Leading zero", "Compound", "Shared blue", "Shared red"):
            self.assertIsNone(rows[title]["web"])
        for title in ("Shared blue", "Shared red"):
            self.assertIn("Needs review", rows[title]["buckets"])
            self.assertNotIn("Missing from website", rows[title]["buckets"])
        self.assertEqual(rows["Verified invoice"]["reasons"], ["Verified invoice"])

    def test_unsupported_link_and_duplicate_invoice_suppress_absence(self):
        self.item("Unsupported", product_url="https://example.com/product/x")
        self.item("Invoice one", ebms_invoice_number="0009")
        self.item("Invoice two", ebms_invoice_number="0009")
        data = self.run_report(snapshots([listing("invoice", verified_invoice="0009")]))
        for row in data["rows"]:
            self.assertIn("Needs review", row["buckets"])
            self.assertNotIn("Missing from website", row["buckets"])
            self.assertNotIn("Missing from CrossCut", row["buckets"])

    def test_cross_method_listing_collision_includes_hidden_inventory(self):
        self.item("Explicit sold", product_url=BASE + "shared/", quantity_available=0)
        self.item("SKU current", item_number="001")
        data = snapshots([listing("shared", "001")])
        for state in ("current", "sold"):
            result = self.run_report(data, state=state)
            row = next(r for r in result["rows"] if r["item"])
            self.assertIn("Needs review", row["buckets"])
            self.assertNotIn("Matched", row["buckets"])
            self.assertNotIn("Sold-status mismatch", row["buckets"])
            self.assertTrue(any("multiple CrossCut" in f for f in row["flags"]))

    def test_parent_variant_stock_cannot_prove_sold_mismatch(self):
        self.item("Glider blue", quantity_available=0, product_url=BASE + "glider/")
        data = self.run_report(
            snapshots([listing("glider", variant_required=True)]), state="sold"
        )
        self.assertIn("Needs review", data["rows"][0]["buckets"])
        self.assertNotIn("Sold-status mismatch", data["rows"][0]["buckets"])

    def test_calendar_month_boundary_excludes_legacy_and_future(self):
        from datetime import datetime
        from datetime import timezone as tz

        now = datetime(2026, 3, 31, 12, tzinfo=tz.utc)
        item = self.item(quantity_available=2)
        for stamp in (
            datetime(2026, 2, 28, 12, tzinfo=tz.utc),
            now + timedelta(seconds=1),
        ):
            sale = SetTagSale.objects.create(
                item=item, quantity=1, remaining_quantity=2
            )
            SetTagSale.objects.filter(pk=sale.pk).update(sold_at=stamp)
        data = self.run_report(
            snapshots(now=now), state="recent", n=1, unit="months", now=now
        )
        self.assertEqual(len(data["rows"][0]["sales"]), 1)
        self.assertIn("Partial", data["rows"][0]["sales"][0])

    def test_marietta_import_provenance_includes_previously_sold_rows(self):
        SetTagItem.objects.create(
            description="Imported historical",
            location="Previously Sold",
            source_row=2,
            quantity_available=0,
        )
        SetTagItem.objects.create(
            description="Other store", location="Other", quantity_available=1
        )
        response = self.client.get(reverse("set_tag_audit") + "?state=sold")
        self.assertContains(response, "Imported historical")
        self.assertNotContains(response, "Other store")

    def test_changed_roots_invalidate_photo_snapshot_on_get(self):
        SetTagPhotoRoot.objects.create(name="Approved", folder_id="root")
        SetTagAuditSnapshot.objects.create(
            source="photos", data={**snapshots()["photos"], "root_scope": []}
        )
        response = self.client.get(reverse("set_tag_audit"))
        self.assertContains(response, "Approved root scope changed")
        self.assertFalse(dict(response.context["sources"])["photos"]["fresh"])


def test_drive_empty_page_continuation_incomplete_and_nested_roots():
    drive = object.__new__(DriveMetadata)
    drive._get = Mock(
        side_effect=[{"files": [], "nextPageToken": "next"}, {"files": [{"id": "a"}]}]
    )
    assert drive.children("root") == [{"id": "a"}]
    assert drive._get.call_args.args[1]["pageToken"] == "next"
    drive._get = Mock(return_value={"files": [], "incompleteSearch": True})
    with pytest.raises(ValueError, match="incompleteSearch"):
        drive.children("root")
    api = Mock()
    api.folder.side_effect = lambda fid: {"id": fid, "mimeType": FOLDER}
    api.children.side_effect = lambda fid: (
        [{"id": "nested", "mimeType": FOLDER}]
        if fid == "root"
        else [{"id": "product", "mimeType": FOLDER}] if fid == "nested" else []
    )
    rows, errors = scan_roots(
        [
            SimpleNamespace(pk=1, folder_id="root", collection_id=None),
            SimpleNamespace(pk=2, folder_id="nested", collection_id=None),
        ],
        api,
    )
    assert not errors
    assert len({r["id"] for r in rows}) == len(rows) == 3
    assert api.children.call_count == 3
    assert next(r for r in rows if r["id"] == "product")["state"] == "empty"


def test_parser_furniture_scope_conflict_variable_and_failure():
    html = """<ul><li class="product product_cat-poly-furniture" data-product_sku="0001+0002"><a href="https://www.greenacresoutdoor.com/product/bristol-counter/"><h2 class="woocommerce-loop-product__title">Bristol Counter</h2></a>SOLD 2 in stock</li><li class="product product_cat-sheds"><a href="https://www.greenacresoutdoor.com/product/shed/">Shed</a></li><li class="product product_cat-furniture product-type-variable" data-product_sku="0099"><a href="https://www.greenacresoutdoor.com/product/comfo-back-single-glider/">Comfo-Back Single Glider</a>Sale 20% off</li></ul>"""
    rows = parse_cards(html, "sale")
    assert len(rows) == 2
    assert rows[0]["skus"] == ["0001+0002"]
    assert rows[0]["signals"] == ["sold", "stock"]
    assert rows[1]["skus"] == [] and rows[1]["signals"] == []
    with pytest.raises(ValueError):
        parse_cards("<p>blocked</p>", "stock")


def test_drive_runtime_scope_is_required_and_redirects_are_not_followed():
    with override_settings(
        CROSSCUT_AUDIT_DRIVE_TOKEN_PROVIDER="runtime.provider"
    ), patch(
        "inventory.services.set_tag_audit_refresh.import_string",
        return_value=lambda: {
            "access_token": "fixture",
            "scopes": ["https://www.googleapis.com/auth/drive"],
        },
    ):
        with pytest.raises(ValueError, match="metadata.readonly only"):
            DriveMetadata()
    drive = object.__new__(DriveMetadata)
    drive.token = "fixture"
    with patch("inventory.services.set_tag_audit_refresh.requests.get") as get:
        get.return_value.status_code = 302
        with pytest.raises(ValueError, match="Unexpected Drive response"):
            drive.folder("root")
        assert get.call_args.kwargs["allow_redirects"] is False
    with pytest.raises(ValueError, match="Invalid configured folder"):
        drive.folder("https://evil.test/")

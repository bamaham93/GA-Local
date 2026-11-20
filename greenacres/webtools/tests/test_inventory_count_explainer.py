from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from stores.models import Store
from webtools.inventory_count_explainer import (
    check_inventory_count_row,
    make_manual_row,
    parse_inventory_count_export,
    plain_text_explanation,
)


class InventoryCountExplainerTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="count-user", password="pass"
        )
        self.store, _ = Store.objects.get_or_create(
            code="marietta",
            defaults={"name": "Marietta"},
        )

    def _cup_holder_row(self):
        return make_manual_row(
            product_id="BD-CU-HO-TG",
            processed=Decimal("0"),
            ordered_in=Decimal("4"),
            received=Decimal("0"),
            ordered_out=Decimal("4"),
            shipped=Decimal("4"),
            net_ordered=Decimal("0"),
            on_hand=Decimal("-4"),
        )

    def test_covered_negative_stock_explains_the_open_purchase_order(self):
        findings = check_inventory_count_row(self._cup_holder_row())

        self.assertEqual(findings[0].code, "NEGATIVE_COVERED")
        self.assertIn("open PO covers it", findings[0].headline)
        self.assertIn("On hand becomes 0 once they arrive.", findings[0].look_for[1])
        self.assertIn("BD-CU-HO-TG", plain_text_explanation(self._cup_holder_row()))

    def test_math_mismatch_is_reported_before_diagnosis(self):
        row = make_manual_row(
            product_id="BAD",
            processed=Decimal("12"),
            ordered_in=Decimal("0"),
            received=Decimal("0"),
            ordered_out=Decimal("0"),
            shipped=Decimal("4"),
            net_ordered=Decimal("12"),
            on_hand=Decimal("12"),
        )

        findings = check_inventory_count_row(row)

        self.assertEqual([finding.code for finding in findings], ["MATH_MISMATCH"])

    def test_parser_reconciles_a_paged_report_stream(self):
        export = "\t".join(
            [
                "Incoming",
                "Outgoing",
                "Product ID",
                "Descriptions 1 & 2",
                "Count",
                "Ordered",
                "Received",
                "Ordered",
                "Shipped",
                "Net Ordered",
                "On Hand",
                "BD-CU-HO-TG",
                "0",
                "4",
                "0",
                "4",
                "4",
                "0",
                "-4",
                "Cup Holder",
                "Color: Turf Green",
                "Physical Count:",
                "Totals",
                "0",
                "4",
                "0",
                "4",
                "4",
                "0",
                "-4",
            ]
        )

        result = parse_inventory_count_export(export)

        self.assertTrue(result.totals_match)
        self.assertEqual(len(result.rows), 1)
        self.assertEqual(result.rows[0].description, "Cup Holder / Color: Turf Green")
        self.assertEqual(check_inventory_count_row(result.rows[0])[0].code, "NEGATIVE_COVERED")

    def test_requires_authentication(self):
        response = self.client.get(reverse("inventory_count_explainer"))

        self.assertEqual(response.status_code, 302)

    def test_manual_entry_renders_paste_ready_explanation_and_flow(self):
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("inventory_count_explainer"),
            {
                "action": "manual",
                "manual-warehouse": self.store.pk,
                "manual-product_id": "BD-CU-HO-TG",
                "manual-processed": "0",
                "manual-ordered_in": "4",
                "manual-received": "0",
                "manual-ordered_out": "4",
                "manual-shipped": "4",
                "manual-net_ordered": "0",
                "manual-on_hand": "-4",
            },
        )

        self.assertContains(response, "Paste-ready explanation")
        self.assertContains(response, 'data-count-flow')
        self.assertContains(response, "On hand becomes 0 once they arrive.")

    def test_csv_import_builds_a_warehouse_labeled_worklist(self):
        self.client.force_login(self.user)
        export = "\t".join(
            [
                "BD-CU-HO-TG",
                "0",
                "4",
                "0",
                "4",
                "4",
                "0",
                "-4",
                "Cup Holder",
                "Totals",
                "0",
                "4",
                "0",
                "4",
                "4",
                "0",
                "-4",
            ]
        ).encode()

        response = self.client.post(
            reverse("inventory_count_explainer"),
            {
                "action": "import",
                "import-warehouse": self.store.pk,
                "import-export_date": "2026-11-20",
                "import-export_file": SimpleUploadedFile(
                    "marietta-count.csv", export, content_type="text/csv"
                ),
            },
        )

        self.assertContains(response, "Marietta worklist")
        self.assertContains(response, "Imported row totals match")
        self.assertContains(response, "NEGATIVE_COVERED")

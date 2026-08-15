from django.test import TestCase

from inventory.models import ExtraLoadItem, PalletEstimate, POLineItem
from inventory.pallet_engine import POLineItemParser, PalletPacker


SAMPLE_NOTES = """
1. Qty: 2; Vendor: BERGAR; Product Code: BGPECC2131-SO-NF; Description: Comfo Back Poly COUNTER Chair
2. Qty: 6; Vendor: BERGAR; Product Code: BGPFAC3240-SG; Description: Comfo Back Folding Poly Adirondack Chair
"""


class POLineItemParserTests(TestCase):
    def test_parse_notes_field_extracts_po_line_items(self):
        parsed = POLineItemParser.parse_notes_field(SAMPLE_NOTES)

        self.assertEqual(len(parsed), 2)
        self.assertEqual(parsed[0]["sku"], "BGPECC2131-SO-NF")
        self.assertEqual(parsed[0]["quantity"], 2)
        self.assertEqual(parsed[0]["vendor"], "BERGAR")
        self.assertEqual(parsed[1]["description"], "Comfo Back Folding Poly Adirondack Chair")

    def test_parse_notes_field_ignores_unparseable_lines(self):
        parsed = POLineItemParser.parse_notes_field("Imported from PO shipping PDF.")

        self.assertEqual(parsed, [])


class PalletPackerTests(TestCase):
    def test_simulate_with_variance_returns_distribution(self):
        parsed = POLineItemParser.parse_notes_field(SAMPLE_NOTES)

        results = PalletPacker().simulate_with_variance(parsed, num_runs=20)

        self.assertEqual(len(results["results"]), 20)
        self.assertGreaterEqual(results["center"], 1)
        self.assertLessEqual(results["min"], results["low"])
        self.assertLessEqual(results["low"], results["center"])
        self.assertLessEqual(results["center"], results["high"])
        self.assertLessEqual(results["high"], results["max"])


class PalletEstimationSignalTests(TestCase):
    def test_furniture_item_save_creates_line_items_and_estimate(self):
        item = ExtraLoadItem.objects.create(
            name="Patio Furniture",
            category=ExtraLoadItem.Category.FURNITURE,
            notes=SAMPLE_NOTES,
        )

        self.assertEqual(item.po_line_items.count(), 2)
        estimate = item.pallet_estimate
        self.assertGreaterEqual(estimate.center_estimate, 1)
        self.assertEqual(len(estimate.simulation_data), 20)
        self.assertGreaterEqual(estimate.confidence, 1)
        self.assertLessEqual(estimate.confidence, 100)

    def test_non_furniture_item_save_does_not_create_estimate(self):
        item = ExtraLoadItem.objects.create(
            name="Shade Parts",
            category=ExtraLoadItem.Category.SHADE_COMPONENT,
            notes=SAMPLE_NOTES,
        )

        self.assertEqual(POLineItem.objects.filter(extra_load_item=item).count(), 0)
        self.assertFalse(PalletEstimate.objects.filter(extra_load_item=item).exists())

    def test_category_change_to_non_furniture_clears_existing_records(self):
        item = ExtraLoadItem.objects.create(
            name="Patio Furniture",
            category=ExtraLoadItem.Category.FURNITURE,
            notes=SAMPLE_NOTES,
        )

        item.category = ExtraLoadItem.Category.MISC
        item.save(update_fields=["category"])

        self.assertEqual(item.po_line_items.count(), 0)
        self.assertFalse(PalletEstimate.objects.filter(extra_load_item=item).exists())

    def test_reparse_replaces_old_line_items(self):
        item = ExtraLoadItem.objects.create(
            name="Patio Furniture",
            category=ExtraLoadItem.Category.FURNITURE,
            notes=SAMPLE_NOTES,
        )

        item.notes = "1. Qty: 1; Vendor: ECWOOD; Product Code: EC123; Description: Table"
        item.save(update_fields=["notes"])

        self.assertEqual(item.po_line_items.count(), 1)
        line = item.po_line_items.get()
        self.assertEqual(line.sku, "EC123")
        self.assertEqual(line.quantity, 1)

    def test_missing_parseable_notes_clears_existing_records(self):
        item = ExtraLoadItem.objects.create(
            name="Patio Furniture",
            category=ExtraLoadItem.Category.FURNITURE,
            notes=SAMPLE_NOTES,
        )

        item.notes = "Imported from PO shipping PDF."
        item.save(update_fields=["notes"])

        self.assertEqual(item.po_line_items.count(), 0)
        self.assertFalse(PalletEstimate.objects.filter(extra_load_item=item).exists())

    def test_pallet_estimate_variance_uses_actual_received_count(self):
        item = ExtraLoadItem.objects.create(
            name="Patio Furniture",
            category=ExtraLoadItem.Category.FURNITURE,
            notes=SAMPLE_NOTES,
        )
        estimate = item.pallet_estimate
        estimate.pallets_received = estimate.center_estimate + 2

        self.assertEqual(estimate.variance, 2)

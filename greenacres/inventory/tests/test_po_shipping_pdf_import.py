from datetime import date
from decimal import Decimal
from io import BytesIO

import pytest

from accounts.models import UserProfile
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core import signing
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from inventory.models import (
    ExtraLoadItem,
    HistoricalInventoryItem,
    POShippingShedLink,
    Shed,
    ShedOption,
    ShedOptionAssignment,
    TruckLoad,
)
from inventory.services.po_shipping_pdf import (
    POShippingLine,
    POShippingRow,
    compare_po_shipping_rows,
    get_known_customer_codes,
    get_nonstandard_vendor_codes,
    po_shipping_row_snapshot,
    parse_po_shipping_rows,
)
from leadtime.models import Manufacturer
from reportlab.pdfgen import canvas
from stores.models import Store
from inventory.views import PO_SHED_LINK_SIGNING_SALT

User = get_user_model()


@pytest.mark.fast
class POShippingPdfParserTests(SimpleTestCase):
    def test_parses_labeled_po_shipping_dates(self):
        rows = parse_po_shipping_rows(
            """
            Purchase Order: 12345
            Shipping Date: 08/12/2026

            P.O. ABC-778 Ship Date 2026-08-15
            """
        )

        self.assertEqual(
            [(row.po_number, row.shipping_date) for row in rows],
            [
                ("12345", date(2026, 8, 12)),
                ("ABC-778", date(2026, 8, 15)),
            ],
        )

    def test_parses_table_rows_after_po_ship_header(self):
        rows = parse_po_shipping_rows(
            """
            PO Number Ship Date
            50001 08/17/2026
            50002 08/20/2026
            """
        )

        self.assertEqual(
            [(row.po_number, row.shipping_date) for row in rows],
            [
                ("50001", date(2026, 8, 17)),
                ("50002", date(2026, 8, 20)),
            ],
        )

    def test_parses_purchase_orders_by_eta_report_rows(self):
        rows = parse_po_shipping_rows(
            """
            Product ID PO NumberVendor IDReceivedETA Date
            Purchase Orders by ETA
            DescriptionOrderedOrder Date
            4.00 PO#M179968BERGARBGESCC2131-BW 7/26/2026 - Comfo Back Poly Swivel COUNTER Chair7/5/2026
            1.00 PO#M179968BERGARBGHRT0048C-BW 7/26/2026 - Harbor 48 Round Table7/5/2026
            1.00 PO#179724ECWOODEC-CCLA0001-NT 7/27/2026 - Calistoga Chair Left Arm6/22/2026
            4.00 PO#M179303WINV ALWV-GR-CH-CO-CG/BK10/4/2026 - Great Bay COUNTER Chair6/4/2026
            """
        )

        self.assertEqual(
            [(row.po_number, row.shipping_date) for row in rows],
            [
                ("M179968", date(2026, 7, 26)),
                ("179724", date(2026, 7, 27)),
                ("M179303", date(2026, 10, 4)),
            ],
        )
        self.assertEqual(len(rows[0].lines), 2)
        self.assertEqual(rows[0].lines[0].ordered, "4.00")
        self.assertEqual(
            rows[0].lines[0].vendor_product_code, "BERGARBGESCC2131-BW"
        )
        self.assertEqual(
            rows[0].lines[1].vendor_product_code, "BERGARBGHRT0048C-BW"
        )
        self.assertEqual(rows[0].lines[1].description, "Harbor 48 Round Table")
        self.assertEqual(rows[0].lines[1].order_date, date(2026, 7, 5))

    def test_parses_received_quantities_from_purchase_orders_by_eta_report(self):
        rows = parse_po_shipping_rows(
            """
            Product ID PO NumberVendor IDReceivedETA Date
            Purchase Orders by ETA
            DescriptionOrderedOrder Date
            1.00 PO#LS260001LANSTRSPMB1012 09/30/2026 1.00 Deluxe Shed LS26000109/02/2026
            2.00 PO#M181356BERGARBGCHAIR 10/05/2026 - Patio Chair08/29/2026
            """
        )

        self.assertEqual(rows[0].received_quantity, Decimal("1.00"))
        self.assertTrue(rows[0].is_received)
        self.assertEqual(rows[0].lines[0].received_quantity, Decimal("1.00"))
        self.assertIsNone(rows[1].received_quantity)
        self.assertFalse(rows[1].is_received)

    def test_nonstandard_vendor_codes_are_checked_before_standard_shape(self):
        rows = parse_po_shipping_rows(
            """
            Product ID PO NumberVendor IDReceivedETA Date
            Purchase Orders by ETA
            1.00 PO#179725BEADAMOUTBD-8X12 8/3/2026 - Beaver Dam Shed7/18/2026
            """,
            nonstandard_vendor_codes={"BEADAMOUT"},
        )

        self.assertEqual(rows[0].po_number, "179725")
        self.assertEqual(rows[0].lines[0].vendor_code, "BEADAMOUT")
        self.assertEqual(rows[0].lines[0].product_code, "BD-8X12")
        self.assertEqual(rows[0].shipping_date, date(2026, 8, 3))

    def test_parses_known_customer_code_before_vendor_code(self):
        rows = parse_po_shipping_rows(
            """
            Product ID PO NumberVendor IDReceivedETA Date
            Purchase Orders by ETA
            1.00 PO#M181111CUST001BERGARBGCHAIR 8/12/2026 - Customer Chair7/18/2026
            """,
            known_customer_codes={"CUST001"},
        )

        self.assertEqual(rows[0].primary_customer_code, "CUST001")
        self.assertEqual(rows[0].lines[0].customer_code, "CUST001")
        self.assertEqual(rows[0].lines[0].vendor_product_code, "BERGARBGCHAIR")

    def test_parses_customer_code_before_known_vendor_code(self):
        rows = parse_po_shipping_rows(
            """
            Product ID PO NumberVendor IDReceivedETA Date
            Purchase Orders by ETA
            1.00 PO#M181112ABC123BERGARBGCHAIR 8/12/2026 - Customer Chair7/18/2026
            """,
            known_vendor_codes={"BERGAR"},
        )

        self.assertEqual(rows[0].primary_customer_code, "ABC123")
        self.assertEqual(rows[0].lines[0].vendor_product_code, "BERGARBGCHAIR")


class POShippingComparisonTests(TestCase):
    def _create_shed(self, serial="LS260001"):
        return Shed.objects.create(
            serial=serial,
            customer_code="GAGA",
            width=Shed.Width.W10,
            length=Shed.Length.L12,
            style=Shed.Style.MONTEREY,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.DUAL_BLACK,
            status=Shed.Status.ORDERED,
        )

    def test_customer_codes_are_loaded_from_crosscut_records(self):
        Shed.objects.create(
            serial="LS260001",
            customer_code="  cust001  ",
            width=Shed.Width.W10,
            length=Shed.Length.L12,
            style=Shed.Style.MONTEREY,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.DUAL_BLACK,
            status=Shed.Status.ORDERED,
        )
        ExtraLoadItem.objects.create(
            name="PO M181111",
            customer_code="furn123",
        )

        self.assertEqual(get_known_customer_codes(), {"CUST001", "FURN123"})

    def test_nonstandard_vendor_codes_are_loaded_from_historical_inventory(self):
        # Migrations seed manufacturers, some of which are themselves
        # nonstandard, so compare against the codes this test adds.
        seeded = get_nonstandard_vendor_codes()
        HistoricalInventoryItem.objects.create(
            vendor_code="BEADAMOUT",
            serial_number="BD-001",
        )
        HistoricalInventoryItem.objects.create(
            vendor_code="ECWOOD",
            serial_number="EC-001",
        )

        self.assertEqual(get_nonstandard_vendor_codes() - seeded, {"BEADAMOUT"})

    def test_nonstandard_vendor_codes_are_loaded_from_manufacturers(self):
        seeded = get_nonstandard_vendor_codes()
        Manufacturer.objects.create(
            code="BEADAMOUT",
            name="Beaver Dam Outdoors",
        )

        self.assertEqual(get_nonstandard_vendor_codes() - seeded, {"BEADAMOUT"})

    def test_nonstandard_vendor_code_is_promoted_to_comparison_row(self):
        HistoricalInventoryItem.objects.create(
            vendor_code="BEADAMOUT",
            serial_number="BD-001",
        )
        rows = parse_po_shipping_rows(
            """
            Product ID PO NumberVendor IDReceivedETA Date
            Purchase Orders by ETA
            1.00 PO#179725BEADAMOUTBD-8X12 8/3/2026 - Beaver Dam Shed7/18/2026
            """,
            nonstandard_vendor_codes=get_nonstandard_vendor_codes(),
        )

        comparisons = compare_po_shipping_rows(rows)

        self.assertEqual(comparisons[0].row.vendor_code, "BEADAMOUT")
        self.assertEqual(comparisons[0].row.title, "PO 179725 - BEADAMOUT")

    def test_comparison_resolves_nonstandard_vendor_when_parser_did_not(self):
        HistoricalInventoryItem.objects.create(
            vendor_code="BEADAMOUT",
            serial_number="BD-001",
        )
        rows = parse_po_shipping_rows(
            """
            Product ID PO NumberVendor IDReceivedETA Date
            Purchase Orders by ETA
            1.00 PO#179725BEADAMOUTBD-8X12 8/3/2026 - Beaver Dam Shed7/18/2026
            """
        )

        comparisons = compare_po_shipping_rows(rows)

        self.assertEqual(comparisons[0].row.vendor_code, "BEADAMOUT")
        self.assertEqual(comparisons[0].row.lines[0].product_code, "BD-8X12")

    def test_comparison_resolves_beaver_dam_outdoors_manufacturer(self):
        Manufacturer.objects.create(
            code="BEADAMOUT",
            name="Beaver Dam Outdoors",
        )
        rows = parse_po_shipping_rows(
            """
            Product ID PO NumberVendor IDReceivedETA Date
            Purchase Orders by ETA
            1.00 PO#M179693BEADAMOUTBD-CT-ET-AB 7/27/2026 - Casual Time End Table6/20/2026
            """,
            nonstandard_vendor_codes=get_nonstandard_vendor_codes(),
        )

        comparisons = compare_po_shipping_rows(rows)
        row = comparisons[0].row

        self.assertEqual(row.vendor_code, "BEADAMOUT")
        self.assertEqual(row.vendor_name, "Beaver Dam Outdoors")
        self.assertEqual(row.title, "PO M179693 - Beaver Dam Outdoors")
        self.assertEqual(row.lines[0].product_code, "BD-CT-ET-AB")
        self.assertEqual(row.unmatched_vendor_product_summary, "")

    def test_compares_po_rows_to_extra_load_item_names_and_load_dates(self):
        matching_load = TruckLoad.objects.create(
            year=2026, load_number=12, pickup_date=date(2026, 8, 12)
        )
        other_load = TruckLoad.objects.create(
            year=2026, load_number=13, pickup_date=date(2026, 8, 19)
        )
        ExtraLoadItem.objects.create(
            name="PO 12345 Patio Chairs",
            load=matching_load,
        )
        ExtraLoadItem.objects.create(
            name="PO 99999 Fire Table",
            load=other_load,
        )

        comparisons = compare_po_shipping_rows(
            [
                POShippingRow("12345", date(2026, 8, 12), "PO 12345"),
                POShippingRow("99999", date(2026, 8, 12), "PO 99999"),
                POShippingRow("55555", date(2026, 8, 12), "PO 55555"),
            ]
        )

        self.assertEqual([comparison.status for comparison in comparisons], [
            "matched",
            "date_mismatch",
            "missing",
        ])
        self.assertEqual(comparisons[0].matched_items[0].name, "PO 12345 Patio Chairs")
        self.assertEqual(comparisons[2].matching_loads, [matching_load])

    def test_ls_po_exact_match_targets_crosscut_shed_not_load(self):
        shed = self._create_shed("LS260001")
        TruckLoad.objects.create(
            year=2026, load_number=12, pickup_date=date(2026, 8, 12)
        )

        comparisons = compare_po_shipping_rows(
            [POShippingRow("LS260001", date(2026, 8, 12), "LS260001 08/12/2026")]
        )

        self.assertEqual(comparisons[0].status, "shed_ready")
        self.assertEqual(comparisons[0].matched_sheds, [shed])
        self.assertEqual(comparisons[0].matching_loads, [])
        self.assertEqual(comparisons[0].matched_items, [])

    def test_ls_po_without_matching_shed_needs_review(self):
        comparisons = compare_po_shipping_rows(
            [POShippingRow("LS260099", None, "PO LS260099")]
        )

        self.assertEqual(comparisons[0].status, "shed_not_found")
        self.assertEqual(comparisons[0].matched_sheds, [])

    def test_ls_po_with_multiple_matching_sheds_is_ambiguous(self):
        first = self._create_shed("LS260001")
        second = self._create_shed("LS260001")

        comparisons = compare_po_shipping_rows(
            [POShippingRow("LS260001", None, "PO LS260001")]
        )

        self.assertEqual(comparisons[0].status, "shed_ambiguous")
        self.assertEqual(comparisons[0].matched_sheds, [first, second])

    def test_ls_po_already_linked_is_reported(self):
        shed = self._create_shed("LS260001")
        link = POShippingShedLink.objects.create(
            shed=shed,
            po_number="LS260001",
            normalized_po_number="LS260001",
        )

        comparisons = compare_po_shipping_rows(
            [POShippingRow("LS260001", None, "PO LS260001")]
        )

        self.assertEqual(comparisons[0].status, "shed_linked")
        self.assertEqual(comparisons[0].shed_link, link)

    def test_ls_po_conflicts_when_matching_shed_already_has_different_link(self):
        shed = self._create_shed("LS260001")
        POShippingShedLink.objects.create(
            shed=shed,
            po_number="LS260099",
            normalized_po_number="LS260099",
        )

        comparisons = compare_po_shipping_rows(
            [POShippingRow("LS260001", None, "PO LS260001")]
        )

        self.assertEqual(comparisons[0].status, "shed_conflict")
        self.assertIn("already linked", comparisons[0].note)

    def test_ls_po_product_code_matches_option_assigned_to_shed(self):
        shed = self._create_shed("LS260001")
        option = ShedOption.objects.create(name="Window", code="SOW1827")
        assignment = ShedOptionAssignment.objects.create(shed=shed, option=option)

        comparisons = compare_po_shipping_rows(
            [
                POShippingRow(
                    "LS260001",
                    None,
                    "PO LS260001",
                    lines=[
                        POShippingLine(
                            ordered="2.00",
                            product_code="SOW1827",
                            description="18x27 Window",
                        )
                    ],
                )
            ]
        )

        option_match = comparisons[0].option_matches[0]
        self.assertEqual(option_match.product_code, "SOW1827")
        self.assertEqual(option_match.option, option)
        self.assertEqual(option_match.assignment, assignment)
        self.assertEqual(option_match.status, "matched")
        self.assertEqual(comparisons[0].option_match_counts["matched"], 1)

    def test_ls_po_product_code_known_but_missing_from_shed(self):
        shed = self._create_shed("LS260001")
        option = ShedOption.objects.create(name="Ridge Vent", code="SORV")
        comparisons = compare_po_shipping_rows(
            [
                POShippingRow(
                    "LS260001",
                    None,
                    "PO LS260001",
                    lines=[POShippingLine(product_code="SO-RV")],
                )
            ]
        )

        option_match = comparisons[0].option_matches[0]
        self.assertEqual(option_match.option, option)
        self.assertIsNone(option_match.assignment)
        self.assertEqual(option_match.status, "missing_on_shed")
        self.assertEqual(shed.option_links.count(), 0)

    def test_ls_po_product_code_without_matching_option_is_unknown(self):
        self._create_shed("LS260001")
        comparisons = compare_po_shipping_rows(
            [
                POShippingRow(
                    "LS260001",
                    None,
                    "PO LS260001",
                    lines=[POShippingLine(product_code="SOZZ999")],
                )
            ]
        )

        option_match = comparisons[0].option_matches[0]
        self.assertIsNone(option_match.option)
        self.assertEqual(option_match.status, "unknown_option")

    def test_ls_po_product_code_with_duplicate_option_codes_needs_review(self):
        self._create_shed("LS260001")
        ShedOption.objects.create(name="Window", code="SOW1827")
        ShedOption.objects.create(name="Window Alt", code="SO-W1827")

        comparisons = compare_po_shipping_rows(
            [
                POShippingRow(
                    "LS260001",
                    None,
                    "PO LS260001",
                    lines=[POShippingLine(product_code="SO W1827")],
                )
            ]
        )

        option_match = comparisons[0].option_matches[0]
        self.assertIsNone(option_match.option)
        self.assertEqual(option_match.status, "ambiguous_option")

    def test_missing_po_without_shipping_date_still_needs_creation(self):
        comparisons = compare_po_shipping_rows(
            [
                POShippingRow("55555", None, "PO 55555"),
            ]
        )

        self.assertEqual(comparisons[0].status, "missing")

    def test_resolves_vendor_from_manufacturer_codes(self):
        Manufacturer.objects.update_or_create(
            code="BERGAR",
            defaults={"name": "Berlin Gardens"},
        )

        comparisons = compare_po_shipping_rows(
            [
                POShippingRow(
                    "M777777",
                    date(2026, 8, 12),
                    "PO M777777",
                    lines=[
                        POShippingLine(
                            vendor_product_code="BERGARBGESCC2131-BW",
                        )
                    ],
                ),
            ]
        )

        row = comparisons[0].row
        self.assertEqual(row.vendor_code, "BERGAR")
        self.assertEqual(row.vendor_name, "Berlin Gardens")
        self.assertEqual(row.title, "PO M777777 - Berlin Gardens")
        self.assertEqual(row.lines[0].product_code, "BGESCC2131-BW")

    def test_infers_vendor_code_when_manufacturer_is_missing(self):
        comparisons = compare_po_shipping_rows(
            [
                POShippingRow(
                    "M888888",
                    date(2026, 8, 12),
                    "PO M888888",
                    lines=[
                        POShippingLine(
                            vendor_product_code="NEWMFRABC-123",
                        )
                    ],
                ),
            ]
        )

        row = comparisons[0].row
        self.assertEqual(row.vendor_code, "NEWMFR")
        self.assertEqual(row.vendor_name, "")
        self.assertEqual(row.title, "PO M888888 - NEWMFR")
        self.assertEqual(row.lines[0].product_code, "ABC-123")
        self.assertEqual(row.unmatched_vendor_product_summary, "NEWMFRABC-123")

    def test_unknown_vendor_keeps_raw_vendor_product_code_visible(self):
        comparisons = compare_po_shipping_rows(
            [
                POShippingRow(
                    "M179693",
                    date(2026, 7, 27),
                    "PO M179693",
                    lines=[
                        POShippingLine(
                            vendor_product_code="BEADAMOUTBD-CT-ET-AB",
                        ),
                        POShippingLine(
                            vendor_product_code="BEADAMOUTBD-CT-ET-LMG",
                        ),
                    ],
                ),
            ]
        )

        row = comparisons[0].row
        self.assertEqual(row.vendor_code, "BEADAM")
        self.assertEqual(row.vendor_name, "")
        self.assertEqual(row.title, "PO M179693 - BEADAM")
        self.assertEqual(row.lines[0].product_code, "OUTBD-CT-ET-AB")
        self.assertEqual(
            row.unmatched_vendor_product_summary,
            "BEADAMOUTBD-CT-ET-AB (+1 more)",
        )


class POShippingPdfImportViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="poimporter")
        self.management_group, _ = Group.objects.get_or_create(name="Management")
        self.user.groups.add(self.management_group)
        self.client.force_login(self.user)
        self.store, _ = Store.objects.get_or_create(name="Marietta", code="marietta")
        UserProfile.objects.create(user=self.user, default_store=self.store)
        self.load = TruckLoad.objects.create(
            year=2026, load_number=12, pickup_date=date(2026, 8, 12)
        )
        Manufacturer.objects.update_or_create(
            code="BERGAR",
            defaults={"name": "Berlin Gardens"},
        )

    def _create_shed(self, serial="LS260001"):
        return Shed.objects.create(
            serial=serial,
            customer_code="GAGA",
            width=Shed.Width.W10,
            length=Shed.Length.L12,
            style=Shed.Style.MONTEREY,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.DUAL_BLACK,
            status=Shed.Status.ORDERED,
        )

    def _signed_link_payload(self, row):
        return signing.dumps(
            po_shipping_row_snapshot(row),
            salt=PO_SHED_LINK_SIGNING_SALT,
        )

    def test_loads_page_links_to_po_shipping_pdf_import(self):
        response = self.client.get(reverse("loads"))

        self.assertContains(response, reverse("po_shipping_pdf_import"))
        self.assertContains(response, "PO Shipping PDF")

    def test_loads_page_hides_po_shipping_pdf_import_for_non_management_user(self):
        regular_user = User.objects.create_user(username="regularpo")
        UserProfile.objects.create(user=regular_user, default_store=self.store)
        self.client.force_login(regular_user)

        response = self.client.get(reverse("loads"))

        self.assertNotContains(response, reverse("po_shipping_pdf_import"))
        self.assertNotContains(response, "PO Shipping PDF")

    def test_po_shipping_import_requires_management_user(self):
        regular_user = User.objects.create_user(username="regularimport")
        self.client.force_login(regular_user)

        response = self.client.get(reverse("po_shipping_pdf_import"))

        self.assertEqual(response.status_code, 403)

    def test_shed_link_endpoint_requires_management_user(self):
        regular_user = User.objects.create_user(username="regularlink")
        self.client.force_login(regular_user)
        shed = self._create_shed("LS260001")
        row = POShippingRow("LS260001", None, "PO LS260001")

        response = self.client.post(
            reverse("po_shed_link_create"),
            data={
                "shed_id": shed.id,
                "payload": self._signed_link_payload(row),
            },
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(POShippingShedLink.objects.count(), 0)

    def test_extra_load_item_endpoint_requires_management_user(self):
        regular_user = User.objects.create_user(username="regularextra")
        self.client.force_login(regular_user)

        response = self.client.post(
            reverse("po_extra_load_item_create"),
            data={
                "name": "PO 55555",
                "category": ExtraLoadItem.Category.FURNITURE,
                "checklist_type": "ordered_shed",
                "load": self.load.id,
                "store": self.store.id,
            },
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(ExtraLoadItem.objects.filter(name="PO 55555").count(), 0)

    def test_post_compares_uploaded_pdf_without_creating_extra_load_items(self):
        ExtraLoadItem.objects.create(
            name="PO 12345 Patio Chairs",
            load=self.load,
        )
        other_load = TruckLoad.objects.create(
            year=2026, load_number=13, pickup_date=date(2026, 8, 19)
        )
        ExtraLoadItem.objects.create(
            name="PO 99999 Fire Table",
            load=other_load,
        )
        upload = SimpleUploadedFile(
            "po-shipping.pdf",
            _build_pdf(
                [
                    "PO Number Ship Date",
                    "12345 08/12/2026",
                    "99999 08/12/2026",
                    "55555 08/12/2026",
                ]
            ),
            content_type="application/pdf",
        )

        response = self.client.post(
            reverse("po_shipping_pdf_import"),
            data={"pdf": upload},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "PO 12345")
        self.assertContains(response, "Matched")
        self.assertContains(
            response,
            '<span class="badge text-bg-primary">Date Mismatch</span>',
            html=True,
        )
        self.assertContains(response, "PO 55555")
        self.assertContains(
            response,
            '<span class="badge text-bg-danger">Missing</span>',
            html=True,
        )
        self.assertContains(response, "Create Extra Load Item")
        self.assertContains(response, 'class="btn btn-sm btn-danger"')
        self.assertContains(response, 'data-bs-target="#po-extra-load-item-modal"')
        self.assertContains(response, 'data-name="PO 55555"')
        self.assertContains(response, f'data-load="{self.load.id}"')
        self.assertContains(response, "po-import-container")
        self.assertContains(response, "po-comparison-table-wrap")
        self.assertContains(response, "po-comparison-table")
        self.assertContains(response, "po-cell-scroll")
        self.assertContains(response, "po-source-text")
        self.assertNotContains(response, "table-responsive")
        self.assertEqual(ExtraLoadItem.objects.count(), 2)

    def test_received_extra_load_item_is_recorded_and_not_offered_for_load_planning(self):
        item = ExtraLoadItem.objects.create(name="PO M777777 Patio Chairs")
        upload = SimpleUploadedFile(
            "po-shipping.pdf",
            _build_pdf(
                [
                    "Product ID PO NumberVendor IDReceivedETA Date",
                    "1.00 PO#M777777BERGARBGCHAIR 08/12/2026 1.00 Patio Chair07/05/2026",
                ]
            ),
            content_type="application/pdf",
        )

        response = self.client.post(
            reverse("po_shipping_pdf_import"),
            data={"pdf": upload},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Received")
        self.assertContains(response, "Already received")
        self.assertNotContains(response, 'data-name="PO M777777')
        item.refresh_from_db()
        self.assertEqual(item.received_quantity, Decimal("1.00"))

        planner_response = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertNotIn(item, planner_response.context["unassigned_extra_items"])

    def test_received_ls_po_is_linked_and_not_offered_for_load_planning(self):
        shed = self._create_shed("LS260001")
        upload = SimpleUploadedFile(
            "po-shipping.pdf",
            _build_pdf(
                [
                    "Product ID PO NumberVendor IDReceivedETA Date",
                    "1.00 PO#LS260001LANSTRSPMB1012 08/12/2026 1.00 Deluxe Shed LS26000107/18/2026",
                ]
            ),
            content_type="application/pdf",
        )

        response = self.client.post(
            reverse("po_shipping_pdf_import"),
            data={"pdf": upload},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Already received")
        link = POShippingShedLink.objects.get(shed=shed)
        self.assertEqual(link.received_quantity, Decimal("1.00"))

        planner_response = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertNotIn(shed, planner_response.context["unassigned_sheds"])

    def test_missing_po_modal_notes_include_each_report_line(self):
        upload = SimpleUploadedFile(
            "po-shipping.pdf",
            _build_pdf(
                [
                    "4.00 PO#M777777BERGARBGESCC2131-BW 08/12/2026 - Comfo Chair07/05/2026",
                    "1.00 PO#M777777BERGARBGHRT0048C-BW 08/12/2026 - Harbor Table07/05/2026",
                ]
            ),
            content_type="application/pdf",
        )

        response = self.client.post(
            reverse("po_shipping_pdf_import"),
            data={"pdf": upload},
        )

        self.assertContains(response, "PO report lines")
        self.assertContains(response, 'data-name="PO M777777 - Berlin Gardens"')
        self.assertContains(response, "Vendor: Berlin Gardens (BERGAR)")
        self.assertContains(response, "Product Code: BGESCC2131-BW")
        self.assertContains(response, "Description: Comfo Chair")
        self.assertContains(response, "Product Code: BGHRT0048C-BW")
        self.assertContains(response, "Description: Harbor Table")

    def test_missing_po_with_unknown_vendor_links_to_add_vendor(self):
        upload = SimpleUploadedFile(
            "po-shipping.pdf",
            _build_pdf(
                [
                    "1.00 PO#M888888NEWMFRABC-123 08/12/2026 - New Chair07/05/2026",
                ]
            ),
            content_type="application/pdf",
        )

        response = self.client.post(
            reverse("po_shipping_pdf_import"),
            data={"pdf": upload},
        )

        self.assertContains(response, 'data-name="PO M888888 - NEWMFR"')
        self.assertContains(response, "Vendor not matched: NEWMFR")
        self.assertContains(response, "Raw vendor/product: NEWMFRABC-123")
        self.assertContains(response, "Add Vendor")
        self.assertContains(response, "Unmatched Vendor Code: NEWMFR")
        self.assertContains(response, "Product Code: ABC-123")
        self.assertContains(response, "Raw Vendor/Product Code: NEWMFRABC-123")

    def test_missing_po_with_beaver_dam_manufacturer_uses_vendor_name(self):
        Manufacturer.objects.create(
            code="BEADAMOUT",
            name="Beaver Dam Outdoors",
        )
        upload = SimpleUploadedFile(
            "po-shipping.pdf",
            _build_pdf(
                [
                    "1.00 PO#M179693BEADAMOUTBD-CT-ET-AB 07/27/2026 - Casual Time End Table06/20/2026",
                ]
            ),
            content_type="application/pdf",
        )

        response = self.client.post(
            reverse("po_shipping_pdf_import"),
            data={"pdf": upload},
        )

        self.assertContains(
            response,
            'data-name="PO M179693 - Beaver Dam Outdoors"',
        )
        self.assertContains(response, "Vendor Beaver Dam Outdoors (BEADAMOUT)")
        self.assertContains(response, "Vendor: Beaver Dam Outdoors (BEADAMOUT)")
        self.assertContains(response, "Product Code: BD-CT-ET-AB")
        self.assertNotContains(response, "Vendor not matched: BEADAM")

    def test_missing_po_with_customer_code_prefills_modal_and_links_search(self):
        Shed.objects.create(
            serial="LS260001",
            customer_code="CUST001",
            width=Shed.Width.W10,
            length=Shed.Length.L12,
            style=Shed.Style.MONTEREY,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.DUAL_BLACK,
            status=Shed.Status.ORDERED,
            load=self.load,
        )
        upload = SimpleUploadedFile(
            "po-shipping.pdf",
            _build_pdf(
                [
                    "1.00 PO#M181111CUST001BERGARBGCHAIR 08/12/2026 - Customer Chair07/18/2026",
                ]
            ),
            content_type="application/pdf",
        )

        response = self.client.post(
            reverse("po_shipping_pdf_import"),
            data={"pdf": upload},
        )

        self.assertContains(response, "Customer CUST001")
        self.assertContains(
            response,
            f'href="{reverse("search_sheds")}?q=CUST001"',
        )
        self.assertContains(response, 'data-customer-code="CUST001"')
        self.assertContains(response, "Customer code: CUST001.")
        self.assertContains(response, "Customer Code: CUST001")

    def test_ls_po_match_shows_shed_link_action_not_extra_load_item_action(self):
        shed = self._create_shed("LS260001")
        upload = SimpleUploadedFile(
            "po-shipping.pdf",
            _build_pdf(
                [
                    "PO Number Ship Date",
                    "LS260001 08/12/2026",
                ]
            ),
            content_type="application/pdf",
        )

        response = self.client.post(
            reverse("po_shipping_pdf_import"),
            data={"pdf": upload},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Shed Match")
        self.assertContains(response, f'href="{reverse("edit_shed", args=[shed.id])}"')
        self.assertContains(response, "Link PO to Shed")
        self.assertContains(response, "data-po-shed-link-button")
        self.assertNotContains(response, 'data-name="PO LS260001"')
        self.assertEqual(POShippingShedLink.objects.count(), 0)

    def test_ls_po_match_shows_product_id_option_comparison(self):
        shed = self._create_shed("LS260001")
        window = ShedOption.objects.create(name="Window", code="SOW1827")
        ShedOptionAssignment.objects.create(shed=shed, option=window)
        ShedOption.objects.create(name="Ridge Vent", code="SORV")
        upload = SimpleUploadedFile(
            "po-shipping.pdf",
            _build_pdf(
                [
                    "Product ID PO NumberVendor IDReceivedETA Date",
                    "Purchase Orders by ETA",
                    "1.00 PO#LS260001BERGARSOW1827 08/12/2026 - 18x27 Window07/18/2026",
                    "1.00 PO#LS260001BERGARSORV 08/12/2026 - Ridge Vent07/18/2026",
                    "1.00 PO#LS260001BERGARUNKNOWN 08/12/2026 - Mystery Option07/18/2026",
                ]
            ),
            content_type="application/pdf",
        )

        response = self.client.post(
            reverse("po_shipping_pdf_import"),
            data={"pdf": upload},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "PO Options")
        self.assertContains(response, "SOW1827")
        self.assertContains(response, "Window")
        self.assertContains(response, "On Shed")
        self.assertContains(response, "SORV")
        self.assertContains(response, "Ridge Vent")
        self.assertContains(response, "Missing From Shed")
        self.assertContains(response, "UNKNOWN")
        self.assertContains(response, "No Option Code Match")
        self.assertEqual(POShippingShedLink.objects.count(), 0)

    def test_shed_link_endpoint_creates_reviewed_link_from_signed_payload(self):
        shed = self._create_shed("LS260001")
        row = POShippingRow(
            "LS260001",
            date(2026, 8, 12),
            "LS260001 08/12/2026",
            lines=[
                POShippingLine(
                    ordered="1.00",
                    product_code="SOW1827",
                    description="Window",
                )
            ],
        )

        response = self.client.post(
            reverse("po_shed_link_create"),
            data={
                "shed_id": shed.id,
                "payload": self._signed_link_payload(row),
            },
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["ok"])
        link = POShippingShedLink.objects.get()
        self.assertEqual(link.shed, shed)
        self.assertEqual(link.po_number, "LS260001")
        self.assertEqual(link.normalized_po_number, "LS260001")
        self.assertEqual(link.shipping_date, date(2026, 8, 12))
        self.assertEqual(link.created_by, self.user)
        self.assertEqual(link.source_text, "LS260001 08/12/2026")
        self.assertEqual(link.parsed_lines[0]["product_code"], "SOW1827")
        self.assertEqual(payload["link"]["shed_url"], reverse("edit_shed", args=[shed.id]))

    def test_shed_link_endpoint_requires_login(self):
        shed = self._create_shed("LS260001")
        row = POShippingRow("LS260001", None, "PO LS260001")
        self.client.logout()

        response = self.client.post(
            reverse("po_shed_link_create"),
            data={
                "shed_id": shed.id,
                "payload": self._signed_link_payload(row),
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(POShippingShedLink.objects.count(), 0)

    def test_shed_link_endpoint_rejects_invalid_payload(self):
        shed = self._create_shed("LS260001")

        response = self.client.post(
            reverse("po_shed_link_create"),
            data={"shed_id": shed.id, "payload": "bad"},
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()["ok"])
        self.assertEqual(POShippingShedLink.objects.count(), 0)

    def test_shed_link_endpoint_rejects_nonmatching_shed(self):
        shed = self._create_shed("LS260002")
        row = POShippingRow("LS260001", None, "PO LS260001")

        response = self.client.post(
            reverse("po_shed_link_create"),
            data={
                "shed_id": shed.id,
                "payload": self._signed_link_payload(row),
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(POShippingShedLink.objects.count(), 0)

    def test_shed_link_endpoint_is_idempotent_for_same_link(self):
        shed = self._create_shed("LS260001")
        link = POShippingShedLink.objects.create(
            shed=shed,
            po_number="LS260001",
            normalized_po_number="LS260001",
            created_by=self.user,
        )
        row = POShippingRow("LS260001", None, "PO LS260001")

        response = self.client.post(
            reverse("po_shed_link_create"),
            data={
                "shed_id": shed.id,
                "payload": self._signed_link_payload(row),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["link"]["id"], link.id)
        self.assertEqual(POShippingShedLink.objects.count(), 1)

    def test_shed_link_endpoint_rejects_existing_shed_conflict(self):
        shed = self._create_shed("LS260001")
        POShippingShedLink.objects.create(
            shed=shed,
            po_number="LS260099",
            normalized_po_number="LS260099",
            created_by=self.user,
        )
        row = POShippingRow("LS260001", None, "PO LS260001")

        response = self.client.post(
            reverse("po_shed_link_create"),
            data={
                "shed_id": shed.id,
                "payload": self._signed_link_payload(row),
            },
        )

        self.assertEqual(response.status_code, 409)
        self.assertIn("already linked", response.json()["errors"]["__all__"][0])

    def test_modal_create_endpoint_creates_extra_load_item_without_redirect(self):
        response = self.client.post(
            reverse("po_extra_load_item_create"),
            data={
                "name": "PO 55555",
                "category": ExtraLoadItem.Category.FURNITURE,
                "checklist_type": "ordered_shed",
                "customer_code": "cust001",
                "load": self.load.id,
                "store": self.store.id,
                "notes": "Imported from PO shipping PDF. Shipping date: 08/12/2026.",
            },
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["ok"])
        item = ExtraLoadItem.objects.get(name="PO 55555")
        self.assertEqual(item.load, self.load)
        self.assertEqual(item.store, self.store)
        self.assertEqual(item.customer_code, "CUST001")
        self.assertEqual(payload["item"]["display_name"], "PO 55555")
        self.assertEqual(payload["item"]["customer_code"], "CUST001")
        self.assertEqual(payload["item"]["load_url"], reverse("review_load", args=[self.load.id]))

    def test_modal_create_endpoint_returns_validation_errors(self):
        response = self.client.post(
            reverse("po_extra_load_item_create"),
            data={
                "name": "",
                "category": ExtraLoadItem.Category.FURNITURE,
                "checklist_type": "ordered_shed",
            },
        )

        self.assertEqual(response.status_code, 400)
        payload = response.json()
        self.assertFalse(payload["ok"])
        self.assertIn("name", payload["errors"])


def _build_pdf(lines: list[str]) -> bytes:
    buffer = BytesIO()
    pdf_canvas = canvas.Canvas(buffer)
    y = 750
    for line in lines:
        pdf_canvas.drawString(72, y, line)
        y -= 18
    pdf_canvas.save()
    return buffer.getvalue()

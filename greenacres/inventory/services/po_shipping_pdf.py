from __future__ import annotations

import re
from collections import Counter, OrderedDict, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import BinaryIO, Iterable

from django.db import transaction
from django.db.models import Q
from inventory.models import (
    ExtraLoadItem,
    HistoricalInventoryItem,
    POShippingShedLink,
    ShadeStructure,
    Shed,
    ShedOption,
    ShedOptionAssignment,
    TruckLoad,
)
from leadtime.models import Manufacturer
from pdfminer.high_level import extract_text
from pypdf import PdfReader

from .extra_items import receive


class POShippingPdfParseError(ValueError):
    pass


@dataclass
class POShippingLine:
    ordered: str = ""
    received_quantity: Decimal | None = None
    vendor_product_code: str = ""
    vendor_code: str = ""
    vendor_name: str = ""
    product_code: str = ""
    customer_code: str = ""
    shipping_date: date | None = None
    description: str = ""
    order_date: date | None = None
    source_text: str = ""


@dataclass
class POShippingRow:
    po_number: str
    shipping_date: date | None
    source_text: str
    lines: list[POShippingLine] = field(default_factory=list)
    vendor_code: str = ""
    vendor_name: str = ""
    customer_code: str = ""

    @property
    def received_quantity(self) -> Decimal | None:
        quantities = [
            line.received_quantity
            for line in self.lines
            if line.received_quantity is not None and line.received_quantity > 0
        ]
        return sum(quantities, Decimal("0")) if quantities else None

    @property
    def is_received(self) -> bool:
        return self.received_quantity is not None

    @property
    def title(self) -> str:
        if self.vendor_name:
            return f"PO {self.po_number} - {self.vendor_name}"
        if self.vendor_code:
            return f"PO {self.po_number} - {self.vendor_code}"
        return f"PO {self.po_number}"

    @property
    def unmatched_vendor_product_codes(self) -> list[str]:
        codes = []
        for line in self.lines:
            if not line.vendor_code or line.vendor_name or not line.vendor_product_code:
                continue
            code = _compact_vendor_product_code(line.vendor_product_code)
            if code and code not in codes:
                codes.append(code)
        return codes

    @property
    def unmatched_vendor_product_summary(self) -> str:
        codes = self.unmatched_vendor_product_codes
        if not codes:
            return ""
        if len(codes) == 1:
            return codes[0]
        return f"{codes[0]} (+{len(codes) - 1} more)"

    @property
    def customer_codes(self) -> list[str]:
        codes = []
        if self.customer_code:
            codes.append(self.customer_code)
        for line in self.lines:
            if line.customer_code and line.customer_code not in codes:
                codes.append(line.customer_code)
        return codes

    @property
    def primary_customer_code(self) -> str:
        codes = self.customer_codes
        return codes[0] if codes else ""

    @property
    def customer_code_summary(self) -> str:
        codes = self.customer_codes
        if not codes:
            return ""
        if len(codes) == 1:
            return codes[0]
        return f"{codes[0]} (+{len(codes) - 1} more)"


@dataclass
class POShippingComparison:
    row: POShippingRow
    matched_items: list[ExtraLoadItem]
    matching_loads: list[TruckLoad]
    status: str
    note: str
    create_initial: dict[str, object] | None = None
    matched_sheds: list[Shed] = field(default_factory=list)
    shed_link: POShippingShedLink | None = None
    conflicting_shed_link: POShippingShedLink | None = None
    shed_link_payload: str = ""
    option_matches: list[POShippingOptionMatch] = field(default_factory=list)

    @property
    def option_match_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {
            "matched": 0,
            "missing_on_shed": 0,
            "unknown_option": 0,
            "ambiguous_option": 0,
        }
        for option_match in self.option_matches:
            counts[option_match.status] = counts.get(option_match.status, 0) + 1
        return counts


@dataclass
class POShippingOptionMatch:
    product_code: str
    ordered: str = ""
    description: str = ""
    source_text: str = ""
    option: ShedOption | None = None
    assignment: ShedOptionAssignment | None = None
    status: str = "unknown_option"

    @property
    def status_label(self) -> str:
        labels = {
            "matched": "On Shed",
            "missing_on_shed": "Missing From Shed",
            "unknown_option": "No Option Code Match",
            "ambiguous_option": "Duplicate Option Code",
        }
        return labels.get(self.status, "Needs Review")


DATE_PATTERN = (
    r"(?:\d{1,2}[/-]\d{1,2}[/-]\d{2,4}"
    r"|\d{4}[/-]\d{1,2}[/-]\d{1,2}"
    r"|(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?"
    r"|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?"
    r"|Nov(?:ember)?|Dec(?:ember)?)\.?\s+\d{1,2},?\s+\d{2,4})"
)
DATE_RE = re.compile(DATE_PATTERN, re.IGNORECASE)
SHIPPING_DATE_RE = re.compile(
    r"\b(?:ship(?:ping)?(?:\s+date)?|scheduled\s+ship(?:\s+date)?"
    r"|expected\s+ship(?:\s+date)?|delivery\s+date|pickup\s+date|ready\s+date)"
    rf"\s*[:#-]?\s*(?P<date>{DATE_PATTERN})",
    re.IGNORECASE,
)
PO_LABEL_RE = re.compile(
    r"\b(?:P\s*\.?\s*O\s*\.?|purchase\s+order)"
    r"\s*(?:number|num|no\.?)?\s*[:#-]?\s*(?P<po>[A-Z0-9][A-Z0-9-]{2,})",
    re.IGNORECASE,
)
PO_HASH_ROW_RE = re.compile(
    rf"^\s*(?P<ordered>-?\d+(?:\.\d+)?)\s+"
    rf"PO#(?P<po>[A-Z]{{0,3}}\d{{5,7}})"
    rf"(?P<code>.*?)(?P<date>{DATE_PATTERN})"
    rf"\s+(?P<received>-|\d+(?:\.\d+)?)"
    rf"\s*(?:-\s*)?(?P<description>.*?)"
    rf"(?P<order_date>\d{{1,2}}[/-]\d{{1,2}}[/-]\d{{2,4}})?\s*$",
    re.IGNORECASE,
)
TABLE_PO_RE = re.compile(r"\b(?P<po>[A-Z]*\d[A-Z0-9-]{3,})\b", re.IGNORECASE)
CUSTOMER_CODE_RE = re.compile(
    r"\b(?:customer|cust)\s*(?:code|id|#)?\s*[:#-]?\s*"
    r"(?P<code>[A-Z0-9][A-Z0-9-]{2,29})\b",
    re.IGNORECASE,
)
STANDARD_VENDOR_CODE_RE = re.compile(r"^(?P<vendor>(?:[A-Z]\s*){6}\d?)")
TABLE_HEADER_RE = re.compile(
    r"\b(?:P\s*\.?\s*O\s*\.?|purchase\s+order)\b.*\bship", re.IGNORECASE
)
REPORT_COLUMN_HEADER_RE = re.compile(
    r"\b(?:Product ID|ETA Date|Order Date|Vendor ID|PO Number|Description)\b",
    re.IGNORECASE,
)


def extract_po_shipping_rows_from_pdf(pdf_file: BinaryIO) -> list[POShippingRow]:
    text_options = _extract_text_options_from_pdf(pdf_file)
    if not text_options:
        raise POShippingPdfParseError(
            "No readable text was found in the PDF. Scanned PDFs need OCR before import."
        )

    nonstandard_vendor_codes = get_nonstandard_vendor_codes()
    known_customer_codes = get_known_customer_codes()
    known_vendor_codes = get_known_report_vendor_codes()
    parsed_options = [
        parse_po_shipping_rows(
            text,
            nonstandard_vendor_codes=nonstandard_vendor_codes,
            known_customer_codes=known_customer_codes,
            known_vendor_codes=known_vendor_codes,
        )
        for text in text_options
    ]
    return max(parsed_options, key=_row_quality, default=[])


def extract_text_from_pdf(pdf_file: BinaryIO) -> str:
    text_options = _extract_text_options_from_pdf(pdf_file)
    if not text_options:
        raise POShippingPdfParseError(
            "No readable text was found in the PDF. Scanned PDFs need OCR before import."
        )
    return text_options[0]


def _extract_text_options_from_pdf(pdf_file: BinaryIO) -> list[str]:
    text_options = []
    pypdf_text = _extract_text_with_pypdf(pdf_file)
    if pypdf_text.strip():
        text_options.append(pypdf_text)

    try:
        pdf_file.seek(0)
        pdfminer_text = extract_text(pdf_file) or ""
    except Exception as exc:
        if not text_options:
            raise POShippingPdfParseError(
                "Could not read text from the PDF. Make sure it is a text PDF, not a scanned image."
            ) from exc
    else:
        if pdfminer_text.strip():
            text_options.append(pdfminer_text)
    finally:
        _rewind(pdf_file)

    return text_options


def _extract_text_with_pypdf(pdf_file: BinaryIO) -> str:
    try:
        pdf_file.seek(0)
        reader = PdfReader(pdf_file)
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    except Exception:
        return ""
    finally:
        _rewind(pdf_file)


def get_nonstandard_vendor_codes() -> set[str]:
    """Return known vendor codes that do not fit the standard report code shape."""
    historical_vendor_codes = (
        HistoricalInventoryItem.objects.exclude(vendor_code="")
        .values_list("vendor_code", flat=True)
        .distinct()
    )
    manufacturer_codes = (
        Manufacturer.objects.exclude(code="").values_list("code", flat=True).distinct()
    )
    return {
        normalized
        for code in [*historical_vendor_codes, *manufacturer_codes]
        if (normalized := _normalize_match_text(code))
        and not STANDARD_VENDOR_CODE_RE.fullmatch(normalized)
    }


def get_known_customer_codes() -> set[str]:
    """Return customer codes already stored in CrossCut order records."""
    code_queries = [
        Shed.objects.exclude(customer_code__isnull=True)
        .exclude(customer_code="")
        .values_list("customer_code", flat=True)
        .distinct(),
        ShadeStructure.objects.exclude(customer_code__isnull=True)
        .exclude(customer_code="")
        .values_list("customer_code", flat=True)
        .distinct(),
        ExtraLoadItem.objects.exclude(customer_code="")
        .values_list("customer_code", flat=True)
        .distinct(),
        HistoricalInventoryItem.objects.exclude(customer_code="")
        .values_list("customer_code", flat=True)
        .distinct(),
    ]
    return {
        normalized
        for codes in code_queries
        for code in codes
        if (normalized := _normalize_customer_code(code))
    }


def get_known_report_vendor_codes() -> set[str]:
    """Return vendor codes that can identify the vendor portion of a PO row."""
    historical_vendor_codes = (
        HistoricalInventoryItem.objects.exclude(vendor_code="")
        .values_list("vendor_code", flat=True)
        .distinct()
    )
    manufacturer_codes = (
        Manufacturer.objects.exclude(code="").values_list("code", flat=True).distinct()
    )
    return {
        normalized
        for code in [*historical_vendor_codes, *manufacturer_codes]
        if (normalized := _normalize_match_text(code))
    }


def parse_po_shipping_rows(
    text: str,
    nonstandard_vendor_codes: Iterable[str] | None = None,
    known_customer_codes: Iterable[str] | None = None,
    known_vendor_codes: Iterable[str] | None = None,
) -> list[POShippingRow]:
    normalized_nonstandard_vendor_codes = _normalize_vendor_code_exceptions(
        nonstandard_vendor_codes or []
    )
    normalized_customer_codes = _normalize_customer_codes(known_customer_codes or [])
    normalized_vendor_codes = _normalize_vendor_codes(known_vendor_codes or [])
    lines = [
        _normalize_line(line)
        for line in text.replace("\xa0", " ").splitlines()
        if _normalize_line(line)
    ]
    rows: list[POShippingRow] = []
    table_context_remaining = 0

    for index, line in enumerate(lines):
        if TABLE_HEADER_RE.search(line) and not DATE_RE.search(line):
            table_context_remaining = 25
            continue

        if _is_report_column_header(line):
            continue

        row = _parse_po_hash_report_line(
            line,
            nonstandard_vendor_codes=normalized_nonstandard_vendor_codes,
            known_customer_codes=normalized_customer_codes,
            known_vendor_codes=normalized_vendor_codes,
        )
        if row is not None:
            rows.append(row)
            continue

        row = _parse_labeled_po_line(lines, index)
        if row is not None:
            rows.append(row)
            continue

        if table_context_remaining > 0:
            row = _parse_table_po_line(line)
            if row is not None:
                rows.append(row)
            table_context_remaining -= 1

    return _dedupe_rows(rows)


def _row_quality(rows: list[POShippingRow]) -> tuple[int, int]:
    rows_with_dates = sum(1 for row in rows if row.shipping_date)
    return rows_with_dates, len(rows)


def _is_report_column_header(line: str) -> bool:
    return bool(REPORT_COLUMN_HEADER_RE.search(line)) and "PO#" not in line


def compare_po_shipping_rows(
    rows: Iterable[POShippingRow],
) -> list[POShippingComparison]:
    rows = list(rows)
    _resolve_vendor_details(rows)
    shed_matches_by_po, shed_links_by_po, shed_links_by_shed = _resolve_shed_matches(
        rows
    )
    option_lookup = _resolve_option_lookup(rows)
    shipping_dates = {row.shipping_date for row in rows if row.shipping_date}
    loads_by_date: dict[date, list[TruckLoad]] = defaultdict(list)
    for load in TruckLoad.objects.filter(
        pickup_date__in=shipping_dates, received_date__isnull=True
    ).order_by("year", "load_number"):
        loads_by_date[load.pickup_date].append(load)

    extra_items = list(
        ExtraLoadItem.objects.select_related("load", "store").order_by("name", "id")
    )
    normalized_items = [
        (_item_po_key(item), item) for item in extra_items if not item.cancelled
    ]

    comparisons = []
    for row in rows:
        po_key = normalize_po_number(row.po_number)
        matched_sheds = shed_matches_by_po.get(po_key, [])
        if is_ls_po_number(row.po_number):
            status, note, shed_link, conflicting_shed_link = _shed_comparison_status(
                row,
                matched_sheds,
                shed_links_by_po.get(po_key),
                shed_links_by_shed,
            )
            comparison = POShippingComparison(
                row=row,
                matched_items=[],
                matching_loads=[],
                status=status,
                note=note,
                matched_sheds=matched_sheds,
                shed_link=shed_link,
                conflicting_shed_link=conflicting_shed_link,
            )
            comparison.option_matches = _compare_row_options_to_shed(
                row,
                matched_sheds[0] if len(matched_sheds) == 1 else None,
                option_lookup,
            )
            if row.is_received:
                comparison.status = "received"
                comparison.note = _received_po_note(row)
            comparisons.append(comparison)
            continue

        matched_items = [
            item for item_key, item in normalized_items if po_key and po_key == item_key
        ]
        matching_loads = loads_by_date.get(row.shipping_date, [])
        status, note = _comparison_status(row, matched_items)
        if len(matched_items) > 1:
            status, note = (
                "needs_review",
                "Multiple items match this PO. Check them before receiving.",
            )
        elif row.is_received:
            status, note = "received", _received_po_note(row)
        comparisons.append(
            POShippingComparison(
                row=row,
                matched_items=matched_items,
                matching_loads=matching_loads,
                status=status,
                note=note,
            )
        )
    return comparisons


def is_ls_po_number(value: str) -> bool:
    return bool(re.fullmatch(r"LS\d+", normalize_po_number(value)))


def normalize_po_number(value: str) -> str:
    return _normalize_match_text(value)


def normalize_product_code(value: str) -> str:
    return _normalize_match_text(value)


def po_shipping_row_snapshot(row: POShippingRow) -> dict[str, object]:
    return {
        "po_number": row.po_number,
        "normalized_po_number": normalize_po_number(row.po_number),
        "shipping_date": row.shipping_date.isoformat() if row.shipping_date else "",
        "received_quantity": (
            str(row.received_quantity) if row.received_quantity is not None else ""
        ),
        "source_text": row.source_text,
        "lines": [
            {
                "ordered": line.ordered,
                "received_quantity": (
                    str(line.received_quantity)
                    if line.received_quantity is not None
                    else ""
                ),
                "vendor_product_code": line.vendor_product_code,
                "vendor_code": line.vendor_code,
                "vendor_name": line.vendor_name,
                "product_code": line.product_code,
                "customer_code": line.customer_code,
                "shipping_date": (
                    line.shipping_date.isoformat() if line.shipping_date else ""
                ),
                "description": line.description,
                "order_date": line.order_date.isoformat() if line.order_date else "",
                "source_text": line.source_text,
            }
            for line in row.lines
        ],
    }


def parse_snapshot_shipping_date(snapshot: dict[str, object]) -> date | None:
    value = str(snapshot.get("shipping_date") or "")
    return _parse_date_token(value) if value else None


def parse_snapshot_received_quantity(snapshot: dict[str, object]) -> Decimal | None:
    return _parse_quantity(str(snapshot.get("received_quantity") or ""))


def _item_po_key(item):
    if item.po_number:
        return normalize_po_number(item.po_number)
    numbers = re.findall(r"(?i)\bPO\s*#?\s*([A-Z]*[0-9]+)\b", item.name)
    return numbers[0].upper() if len(numbers) == 1 else ""


@transaction.atomic
def record_received_po_quantities(
    rows: Iterable[POShippingRow], *, user=None
) -> tuple[int, int]:
    """Persist positive PO receipt quantities for known planner records.

    Rows do not create new ExtraLoadItems: a positive receipt only annotates
    an existing cargo record, or persists an unambiguous LS shed match. This
    keeps already-received items out of future load planning.
    """

    received_rows = [row for row in rows if row.is_received]
    if not received_rows:
        return 0, 0

    extra_items = list(ExtraLoadItem.objects.select_for_update().order_by("pk"))
    normalized_items = [
        (_item_po_key(item), item) for item in extra_items if not item.cancelled
    ]
    updated_item_ids: set[int] = set()
    updated_shed_links = 0

    for row in received_rows:
        quantity = row.received_quantity
        if quantity is None:
            continue

        if is_ls_po_number(row.po_number):
            if _record_received_shed_link(row, quantity, user=user):
                updated_shed_links += 1
            continue

        po_key = normalize_po_number(row.po_number)
        matches = [item for key, item in normalized_items if po_key and key == po_key]
        if len(matches) == 1 and matches[0].received_quantity != quantity:
            receive(matches[0], user, "PO import", quantity=quantity)
            updated_item_ids.add(matches[0].pk)

    return len(updated_item_ids), updated_shed_links


def _store_received_quantity(instance, quantity: Decimal) -> bool:
    """Store the latest positive reported receipt without re-opening a PO."""

    current = instance.received_quantity
    if current == quantity:
        return False
    instance.received_quantity = quantity
    return True


def _record_received_shed_link(
    row: POShippingRow, quantity: Decimal, *, user=None
) -> bool:
    """Save receipt data for an exact, unambiguous LS PO-to-shed match."""

    po_key = normalize_po_number(row.po_number)
    matching_sheds = [
        shed
        for shed in Shed.objects.filter(serial__istartswith="LS")
        if normalize_po_number(shed.serial) == po_key
    ]
    if len(matching_sheds) != 1:
        return False

    shed = matching_sheds[0]
    link_for_po = POShippingShedLink.objects.filter(normalized_po_number=po_key).first()
    link_for_shed = POShippingShedLink.objects.filter(shed=shed).first()
    if link_for_po and link_for_po.shed_id != shed.id:
        return False
    if link_for_shed and link_for_shed.normalized_po_number != po_key:
        return False

    link = link_for_po or link_for_shed
    if link is None:
        POShippingShedLink.objects.create(
            shed=shed,
            po_number=row.po_number,
            normalized_po_number=po_key,
            shipping_date=row.shipping_date,
            received_quantity=quantity,
            source_text=row.source_text,
            parsed_lines=po_shipping_row_snapshot(row)["lines"],
            created_by=user,
        )
        return True

    update_fields = []
    if _store_received_quantity(link, quantity):
        update_fields.append("received_quantity")
    if row.shipping_date and link.shipping_date != row.shipping_date:
        link.shipping_date = row.shipping_date
        update_fields.append("shipping_date")
    if row.source_text and link.source_text != row.source_text:
        link.source_text = row.source_text
        update_fields.append("source_text")
    line_snapshot = po_shipping_row_snapshot(row)["lines"]
    if line_snapshot and link.parsed_lines != line_snapshot:
        link.parsed_lines = line_snapshot
        update_fields.append("parsed_lines")
    if update_fields:
        link.save(update_fields=[*update_fields, "updated_at"])
        return True
    return False


def compare_po_shipping_link_options(
    link: POShippingShedLink,
) -> list[POShippingOptionMatch]:
    row = POShippingRow(
        po_number=link.po_number,
        shipping_date=link.shipping_date,
        source_text=link.source_text,
        lines=[
            POShippingLine(
                ordered=str(line.get("ordered") or ""),
                received_quantity=_parse_quantity(
                    str(line.get("received_quantity") or "")
                ),
                vendor_product_code=str(line.get("vendor_product_code") or ""),
                vendor_code=str(line.get("vendor_code") or ""),
                vendor_name=str(line.get("vendor_name") or ""),
                product_code=str(line.get("product_code") or ""),
                customer_code=str(line.get("customer_code") or ""),
                shipping_date=_parse_date_token(str(line.get("shipping_date") or "")),
                description=str(line.get("description") or ""),
                order_date=_parse_date_token(str(line.get("order_date") or "")),
                source_text=str(line.get("source_text") or ""),
            )
            for line in link.parsed_lines
            if isinstance(line, dict)
        ],
    )
    return _compare_row_options_to_shed(row, link.shed, _resolve_option_lookup([row]))


def _resolve_shed_matches(
    rows: list[POShippingRow],
) -> tuple[
    dict[str, list[Shed]],
    dict[str, POShippingShedLink],
    dict[int, POShippingShedLink],
]:
    ls_po_numbers = {
        normalize_po_number(row.po_number)
        for row in rows
        if is_ls_po_number(row.po_number)
    }
    if not ls_po_numbers:
        return {}, {}, {}

    candidate_sheds = [
        shed
        for shed in Shed.objects.filter(serial__istartswith="LS").order_by(
            "serial", "id"
        )
        if normalize_po_number(shed.serial) in ls_po_numbers
    ]
    shed_matches_by_po: dict[str, list[Shed]] = defaultdict(list)
    for shed in candidate_sheds:
        shed_matches_by_po[normalize_po_number(shed.serial)].append(shed)

    shed_ids = [shed.id for shed in candidate_sheds]
    link_q = Q(normalized_po_number__in=ls_po_numbers)
    if shed_ids:
        link_q |= Q(shed_id__in=shed_ids)
    links = POShippingShedLink.objects.select_related("shed").filter(link_q)
    shed_links_by_po = {link.normalized_po_number: link for link in links}
    shed_links_by_shed = {link.shed_id: link for link in links}
    return shed_matches_by_po, shed_links_by_po, shed_links_by_shed


def _shed_comparison_status(
    row: POShippingRow,
    matched_sheds: list[Shed],
    po_link: POShippingShedLink | None,
    shed_links_by_shed: dict[int, POShippingShedLink],
) -> tuple[str, str, POShippingShedLink | None, POShippingShedLink | None]:
    po_key = normalize_po_number(row.po_number)
    if not matched_sheds:
        if po_link:
            return (
                "shed_conflict",
                "This PO is already linked to a shed whose serial no longer matches the PO number.",
                None,
                po_link,
            )
        return (
            "shed_not_found",
            "LS PO number did not match any CrossCut shed serial.",
            None,
            None,
        )
    if len(matched_sheds) > 1:
        return (
            "shed_ambiguous",
            "Multiple CrossCut sheds match this LS PO number. Review manually.",
            None,
            None,
        )

    shed = matched_sheds[0]
    shed_link = shed_links_by_shed.get(shed.id)
    if po_link and po_link.shed_id == shed.id:
        return (
            "shed_linked",
            "This LS PO is already linked to the matching shed.",
            po_link,
            None,
        )
    if po_link:
        return (
            "shed_conflict",
            f"This PO is already linked to shed {po_link.shed.serial}.",
            None,
            po_link,
        )
    if shed_link and shed_link.normalized_po_number != po_key:
        return (
            "shed_conflict",
            f"Shed {shed.serial} is already linked to PO {shed_link.po_number}.",
            None,
            shed_link,
        )
    return (
        "shed_ready",
        "LS PO number matches a CrossCut shed. Approve to record the link.",
        None,
        None,
    )


def _resolve_option_lookup(
    rows: list[POShippingRow],
) -> dict[str, list[ShedOption]]:
    product_codes = {
        normalize_product_code(line.product_code or line.vendor_product_code)
        for row in rows
        if is_ls_po_number(row.po_number)
        for line in row.lines
        if normalize_product_code(line.product_code or line.vendor_product_code)
    }
    if not product_codes:
        return {}

    lookup: dict[str, list[ShedOption]] = defaultdict(list)
    for option in ShedOption.objects.exclude(code__isnull=True).exclude(code=""):
        normalized_code = normalize_product_code(option.code or "")
        if normalized_code in product_codes:
            lookup[normalized_code].append(option)
    return lookup


def _compare_row_options_to_shed(
    row: POShippingRow,
    shed: Shed | None,
    option_lookup: dict[str, list[ShedOption]],
) -> list[POShippingOptionMatch]:
    if not row.lines:
        return []

    assignment_by_option_id: dict[int, ShedOptionAssignment] = {}
    if shed is not None:
        assignment_by_option_id = {
            assignment.option_id: assignment
            for assignment in ShedOptionAssignment.objects.select_related(
                "option"
            ).filter(shed=shed)
        }

    matches: list[POShippingOptionMatch] = []
    seen_codes: set[str] = set()
    for line in row.lines:
        product_code = line.product_code or line.vendor_product_code
        normalized_code = normalize_product_code(product_code)
        if not normalized_code or normalized_code in seen_codes:
            continue
        seen_codes.add(normalized_code)

        options = option_lookup.get(normalized_code, [])
        option_match = POShippingOptionMatch(
            product_code=product_code,
            ordered=line.ordered,
            description=line.description,
            source_text=line.source_text,
        )
        if len(options) > 1:
            option_match.status = "ambiguous_option"
        elif not options:
            option_match.status = "unknown_option"
        else:
            option_match.option = options[0]
            option_match.assignment = assignment_by_option_id.get(options[0].id)
            option_match.status = (
                "matched" if option_match.assignment else "missing_on_shed"
            )
        matches.append(option_match)
    return matches


def _resolve_vendor_details(rows: Iterable[POShippingRow]) -> None:
    manufacturer_lookup = [
        (_normalize_match_text(manufacturer.code), manufacturer.code, manufacturer.name)
        for manufacturer in Manufacturer.objects.order_by("code")
        if _normalize_match_text(manufacturer.code)
    ]
    manufacturer_lookup.sort(key=lambda item: len(item[0]), reverse=True)
    nonstandard_vendor_codes = _normalize_vendor_code_exceptions(
        get_nonstandard_vendor_codes()
    )
    default_code_length = _default_vendor_code_length(
        normalized_code for normalized_code, _code, _name in manufacturer_lookup
    )

    for row in rows:
        for line in row.lines:
            _resolve_line_vendor(
                line,
                manufacturer_lookup,
                default_code_length,
                nonstandard_vendor_codes=nonstandard_vendor_codes,
            )

        known_vendor_line = next((line for line in row.lines if line.vendor_name), None)
        if known_vendor_line is not None:
            row.vendor_code = known_vendor_line.vendor_code
            row.vendor_name = known_vendor_line.vendor_name
            continue

        inferred_vendor_line = next(
            (line for line in row.lines if line.vendor_code), None
        )
        if inferred_vendor_line is not None:
            row.vendor_code = inferred_vendor_line.vendor_code


def _resolve_line_vendor(
    line: POShippingLine,
    manufacturer_lookup: list[tuple[str, str, str]],
    default_code_length: int,
    nonstandard_vendor_codes: tuple[str, ...] = (),
) -> None:
    compact_code = _compact_vendor_product_code(line.vendor_product_code)
    normalized_code = _normalize_match_text(compact_code)
    if not normalized_code:
        return

    if line.vendor_code:
        normalized_vendor_code = _normalize_match_text(line.vendor_code)
        for known_normalized, vendor_code, vendor_name in manufacturer_lookup:
            if normalized_vendor_code == known_normalized:
                line.vendor_code = vendor_code
                line.vendor_name = vendor_name
                break
        if not line.product_code and normalized_code.startswith(normalized_vendor_code):
            line.product_code = compact_code[len(normalized_vendor_code) :]
        return

    for normalized_vendor_code, vendor_code, vendor_name in manufacturer_lookup:
        if normalized_code.startswith(normalized_vendor_code):
            line.vendor_code = vendor_code
            line.vendor_name = vendor_name
            line.product_code = compact_code[len(vendor_code) :]
            return

    _apply_nonstandard_vendor_code(line, nonstandard_vendor_codes)
    if line.vendor_code:
        return

    line.vendor_code = normalized_code[:default_code_length]
    line.product_code = compact_code[default_code_length:]


def _default_vendor_code_length(normalized_codes: Iterable[str]) -> int:
    code_lengths = [len(code) for code in normalized_codes if code]
    if not code_lengths:
        return 6

    length_counts = Counter(code_lengths)
    return max(length_counts, key=lambda length: (length_counts[length], length))


def _parse_labeled_po_line(lines: list[str], index: int) -> POShippingRow | None:
    line = lines[index]
    match = PO_LABEL_RE.search(line)
    if not match:
        return None

    window_lines = lines[index : index + 3]
    window = " ".join(window_lines)
    shipping_date = _find_shipping_date(window)
    return POShippingRow(
        po_number=_clean_po_number(match.group("po")),
        shipping_date=shipping_date,
        source_text=line,
        customer_code=_find_customer_code(window),
    )


def _parse_po_hash_report_line(
    line: str,
    nonstandard_vendor_codes: tuple[str, ...] = (),
    known_customer_codes: tuple[tuple[str, str], ...] = (),
    known_vendor_codes: tuple[str, ...] = (),
) -> POShippingRow | None:
    match = PO_HASH_ROW_RE.search(line)
    if not match:
        return None

    shipping_date = _parse_date_token(match.group("date"))
    vendor_product_code = match.group("code").strip()
    customer_code, vendor_product_code = _split_customer_code_from_report_code(
        vendor_product_code,
        known_customer_codes,
        known_vendor_codes,
    )
    line_item = POShippingLine(
        ordered=match.group("ordered").strip(),
        received_quantity=_parse_quantity(match.group("received")),
        vendor_product_code=vendor_product_code,
        customer_code=customer_code,
        shipping_date=shipping_date,
        description=match.group("description").strip(),
        order_date=_parse_date_token(match.group("order_date") or ""),
        source_text=line,
    )
    _apply_nonstandard_vendor_code(line_item, nonstandard_vendor_codes)
    return POShippingRow(
        po_number=_clean_po_number(match.group("po")),
        shipping_date=shipping_date,
        source_text=line,
        lines=[line_item],
        customer_code=customer_code,
    )


def _parse_table_po_line(line: str) -> POShippingRow | None:
    date_matches = list(DATE_RE.finditer(line))
    if not date_matches:
        return None

    first_date_start = date_matches[0].start()
    po_candidates = [
        _clean_po_number(match.group("po"))
        for match in TABLE_PO_RE.finditer(line[:first_date_start])
    ]
    po_candidates = [po for po in po_candidates if not _looks_like_year(po)]
    if not po_candidates:
        return None

    return POShippingRow(
        po_number=po_candidates[-1],
        shipping_date=_parse_date_token(date_matches[-1].group(0)),
        source_text=line,
    )


def _apply_nonstandard_vendor_code(
    line: POShippingLine, nonstandard_vendor_codes: tuple[str, ...] = ()
) -> None:
    compact_code = _compact_vendor_product_code(line.vendor_product_code)
    normalized_value = _normalize_match_text(compact_code)
    for vendor_code in nonstandard_vendor_codes:
        if normalized_value.startswith(vendor_code):
            line.vendor_code = vendor_code
            line.product_code = compact_code[len(vendor_code) :]
            return


def _split_customer_code_from_report_code(
    value: str,
    known_customer_codes: tuple[tuple[str, str], ...] = (),
    known_vendor_codes: tuple[str, ...] = (),
) -> tuple[str, str]:
    value = value.strip()
    compact_code = _compact_vendor_product_code(value)
    normalized_value = _normalize_match_text(compact_code)
    if not normalized_value:
        return "", value

    for normalized_customer_code, customer_code in known_customer_codes:
        if normalized_value.startswith(normalized_customer_code):
            split_at = _raw_prefix_length_for_normalized(
                compact_code,
                normalized_customer_code,
            )
            return customer_code, compact_code[split_at:]

    for normalized_vendor_code in known_vendor_codes:
        vendor_start = normalized_value.find(normalized_vendor_code)
        if vendor_start <= 0:
            continue
        customer_code = normalized_value[:vendor_start]
        if _looks_like_customer_code(customer_code):
            split_at = _raw_prefix_length_for_normalized(
                compact_code,
                customer_code,
            )
            return customer_code, compact_code[split_at:]

    parts = value.split(maxsplit=1)
    if len(parts) == 2 and _looks_like_separated_customer_code(parts[0]):
        return _normalize_customer_code(parts[0]), parts[1].strip()

    return "", value


def _normalize_vendor_code_exceptions(vendor_codes: Iterable[str]) -> tuple[str, ...]:
    normalized_codes = {
        normalized
        for code in vendor_codes
        if (normalized := _normalize_match_text(code))
        and not STANDARD_VENDOR_CODE_RE.fullmatch(normalized)
    }
    return tuple(sorted(normalized_codes, key=len, reverse=True))


def _normalize_vendor_codes(vendor_codes: Iterable[str]) -> tuple[str, ...]:
    normalized_codes = {
        normalized
        for code in vendor_codes
        if (normalized := _normalize_match_text(code))
    }
    return tuple(sorted(normalized_codes, key=len, reverse=True))


def _normalize_customer_codes(
    customer_codes: Iterable[str],
) -> tuple[tuple[str, str], ...]:
    normalized_codes = {}
    for code in customer_codes:
        display_code = _normalize_customer_code(code)
        normalized_code = _normalize_match_text(display_code)
        if normalized_code:
            normalized_codes[normalized_code] = display_code
    return tuple(
        sorted(normalized_codes.items(), key=lambda item: len(item[0]), reverse=True)
    )


def _normalize_customer_code(value: str) -> str:
    return value.strip().upper()


def _raw_prefix_length_for_normalized(value: str, normalized_prefix: str) -> int:
    consumed = ""
    for index, character in enumerate(value):
        if character.isalnum():
            consumed += character.upper()
        if consumed == normalized_prefix:
            return index + 1
    return len(normalized_prefix)


def _looks_like_separated_customer_code(value: str) -> bool:
    normalized = _normalize_match_text(value)
    return _looks_like_customer_code(normalized)


def _looks_like_customer_code(value: str) -> bool:
    normalized = _normalize_match_text(value)
    return 3 <= len(normalized) <= 30 and any(
        character.isdigit() for character in normalized
    )


def _find_customer_code(text: str) -> str:
    match = CUSTOMER_CODE_RE.search(text)
    if not match:
        return ""
    return _normalize_customer_code(match.group("code"))


def _find_shipping_date(text: str) -> date | None:
    labeled_match = SHIPPING_DATE_RE.search(text)
    if labeled_match:
        return _parse_date_token(labeled_match.group("date"))

    date_matches = list(DATE_RE.finditer(text))
    if not date_matches:
        return None
    return _parse_date_token(date_matches[-1].group(0))


def _parse_date_token(value: str) -> date | None:
    value = value.strip().replace(".", "")
    for date_format in (
        "%m/%d/%Y",
        "%m/%d/%y",
        "%m-%d-%Y",
        "%m-%d-%y",
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%b %d, %Y",
        "%b %d %Y",
        "%B %d, %Y",
        "%B %d %Y",
        "%b %d, %y",
        "%b %d %y",
        "%B %d, %y",
        "%B %d %y",
    ):
        try:
            return datetime.strptime(value, date_format).date()
        except ValueError:
            continue
    return None


def _parse_quantity(value: str) -> Decimal | None:
    value = value.strip()
    if value in {"", "-"}:
        return None
    try:
        quantity = Decimal(value)
    except InvalidOperation:
        return None
    return quantity if quantity > 0 else None


def _comparison_status(
    row: POShippingRow, matched_items: list[ExtraLoadItem]
) -> tuple[str, str]:
    if not matched_items:
        if not row.shipping_date:
            return (
                "missing",
                "No Extra Load Item matches this PO number, and no shipping date was found in the PDF.",
            )
        return "missing", "No Extra Load Item matches this PO number."
    if not row.shipping_date:
        return "needs_review", "No shipping date was found for this PO in the PDF."
    if any(
        item.load_id and item.load.pickup_date == row.shipping_date
        for item in matched_items
    ):
        return "matched", "Matched to an Extra Load Item on the same shipping date."
    return (
        "date_mismatch",
        "PO exists, but it is not assigned to a load on this shipping date.",
    )


def _received_po_note(row: POShippingRow) -> str:
    return (
        f"Reported received quantity: {row.received_quantity}. "
        "This PO is not eligible for load placement."
    )


def _dedupe_rows(rows: list[POShippingRow]) -> list[POShippingRow]:
    deduped: OrderedDict[str, POShippingRow] = OrderedDict()
    for row in rows:
        key = _normalize_match_text(row.po_number)
        existing = deduped.get(key)
        if existing is None:
            deduped[key] = row
            continue

        if row.source_text and row.source_text not in existing.source_text:
            existing.source_text = f"{existing.source_text}\n{row.source_text}"
        existing.lines.extend(row.lines)
        if existing.shipping_date is None and row.shipping_date is not None:
            existing.shipping_date = row.shipping_date
        if not existing.customer_code and row.customer_code:
            existing.customer_code = row.customer_code
    return list(deduped.values())


def _normalize_line(line: str) -> str:
    return " ".join(line.strip().split())


def _clean_po_number(value: str) -> str:
    return value.strip().strip("#:;,").upper()


def _normalize_match_text(value: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", value.upper())


def _compact_vendor_product_code(value: str) -> str:
    return re.sub(r"\s+", "", value.strip())


def _looks_like_year(value: str) -> bool:
    return bool(re.fullmatch(r"20\d{2}", value))


def _rewind(pdf_file: BinaryIO) -> None:
    try:
        pdf_file.seek(0)
    except (AttributeError, OSError):
        pass

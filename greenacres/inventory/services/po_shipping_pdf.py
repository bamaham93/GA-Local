from __future__ import annotations

import re
from collections import Counter, OrderedDict, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import BinaryIO, Iterable

from leadtime.models import Manufacturer
from pdfminer.high_level import extract_text
from pypdf import PdfReader

from inventory.models import ExtraLoadItem, HistoricalInventoryItem, TruckLoad


class POShippingPdfParseError(ValueError):
    pass


@dataclass
class POShippingLine:
    ordered: str = ""
    vendor_product_code: str = ""
    vendor_code: str = ""
    vendor_name: str = ""
    product_code: str = ""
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


@dataclass
class POShippingComparison:
    row: POShippingRow
    matched_items: list[ExtraLoadItem]
    matching_loads: list[TruckLoad]
    status: str
    note: str
    create_initial: dict[str, object] | None = None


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
    rf"^\s*(?P<ordered>\d+(?:\.\d+)?)\s+"
    rf"PO#(?P<po>[A-Z]{{0,3}}\d{{5,7}})"
    rf"(?P<code>.*?)(?P<date>{DATE_PATTERN})"
    rf"\s*(?:-\s*)?(?P<description>.*?)"
    rf"(?P<order_date>\d{{1,2}}[/-]\d{{1,2}}[/-]\d{{2,4}})?\s*$",
    re.IGNORECASE,
)
TABLE_PO_RE = re.compile(r"\b(?P<po>[A-Z]*\d[A-Z0-9-]{3,})\b", re.IGNORECASE)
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
    parsed_options = [
        parse_po_shipping_rows(text, nonstandard_vendor_codes=nonstandard_vendor_codes)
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
        Manufacturer.objects.exclude(code="")
        .values_list("code", flat=True)
        .distinct()
    )
    return {
        normalized
        for code in [*historical_vendor_codes, *manufacturer_codes]
        if (normalized := _normalize_match_text(code))
        and not STANDARD_VENDOR_CODE_RE.fullmatch(normalized)
    }


def parse_po_shipping_rows(
    text: str, nonstandard_vendor_codes: Iterable[str] | None = None
) -> list[POShippingRow]:
    normalized_nonstandard_vendor_codes = _normalize_vendor_code_exceptions(
        nonstandard_vendor_codes or []
    )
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
    shipping_dates = {row.shipping_date for row in rows if row.shipping_date}
    loads_by_date: dict[date, list[TruckLoad]] = defaultdict(list)
    for load in TruckLoad.objects.filter(pickup_date__in=shipping_dates).order_by(
        "year", "load_number"
    ):
        loads_by_date[load.pickup_date].append(load)

    extra_items = list(
        ExtraLoadItem.objects.select_related("load", "store").order_by("name", "id")
    )
    normalized_items = [
        (_normalize_match_text(item.name), item)
        for item in extra_items
        if _normalize_match_text(item.name)
    ]

    comparisons = []
    for row in rows:
        po_key = _normalize_match_text(row.po_number)
        matched_items = [
            item for item_key, item in normalized_items if po_key and po_key in item_key
        ]
        matching_loads = loads_by_date.get(row.shipping_date, [])
        status, note = _comparison_status(row, matched_items)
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

        inferred_vendor_line = next((line for line in row.lines if line.vendor_code), None)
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
    )


def _parse_po_hash_report_line(
    line: str, nonstandard_vendor_codes: tuple[str, ...] = ()
) -> POShippingRow | None:
    match = PO_HASH_ROW_RE.search(line)
    if not match:
        return None

    shipping_date = _parse_date_token(match.group("date"))
    vendor_product_code = match.group("code").strip()
    line_item = POShippingLine(
        ordered=match.group("ordered").strip(),
        vendor_product_code=vendor_product_code,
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


def _normalize_vendor_code_exceptions(vendor_codes: Iterable[str]) -> tuple[str, ...]:
    normalized_codes = {
        normalized
        for code in vendor_codes
        if (normalized := _normalize_match_text(code))
        and not STANDARD_VENDOR_CODE_RE.fullmatch(normalized)
    }
    return tuple(sorted(normalized_codes, key=len, reverse=True))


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


def _comparison_status(
    row: POShippingRow, matched_items: list[ExtraLoadItem]
) -> tuple[str, str]:
    if not matched_items:
        if not row.shipping_date:
            return (
                "missing",
                "No Extra Load Item name contains this PO number, and no shipping date was found in the PDF.",
            )
        return "missing", "No Extra Load Item name contains this PO number."
    if not row.shipping_date:
        return "needs_review", "No shipping date was found for this PO in the PDF."
    if any(
        item.load_id and item.load.pickup_date == row.shipping_date
        for item in matched_items
    ):
        return "matched", "Matched to an Extra Load Item on the same shipping date."
    return "date_mismatch", "PO exists, but it is not assigned to a load on this shipping date."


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

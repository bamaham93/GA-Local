from __future__ import annotations

import re
from collections import OrderedDict, defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from typing import BinaryIO, Iterable

from pdfminer.high_level import extract_text
from pypdf import PdfReader

from inventory.models import ExtraLoadItem, TruckLoad


class POShippingPdfParseError(ValueError):
    pass


@dataclass
class POShippingRow:
    po_number: str
    shipping_date: date | None
    source_text: str


@dataclass
class POShippingComparison:
    row: POShippingRow
    matched_items: list[ExtraLoadItem]
    matching_loads: list[TruckLoad]
    status: str
    note: str
    create_url: str = ""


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
TABLE_PO_RE = re.compile(r"\b(?P<po>[A-Z]*\d[A-Z0-9-]{3,})\b", re.IGNORECASE)
TABLE_HEADER_RE = re.compile(
    r"\b(?:P\s*\.?\s*O\s*\.?|purchase\s+order)\b.*\bship", re.IGNORECASE
)


def extract_po_shipping_rows_from_pdf(pdf_file: BinaryIO) -> list[POShippingRow]:
    text = extract_text_from_pdf(pdf_file)
    return parse_po_shipping_rows(text)


def extract_text_from_pdf(pdf_file: BinaryIO) -> str:
    try:
        pdf_file.seek(0)
        text = extract_text(pdf_file) or ""
    except Exception:
        try:
            pdf_file.seek(0)
            reader = PdfReader(pdf_file)
            text = "\n".join(page.extract_text() or "" for page in reader.pages)
        except Exception as pypdf_error:
            raise POShippingPdfParseError(
                "Could not read text from the PDF. Make sure it is a text PDF, not a scanned image."
            ) from pypdf_error
        finally:
            _rewind(pdf_file)
    else:
        _rewind(pdf_file)

    if not text.strip():
        raise POShippingPdfParseError(
            "No readable text was found in the PDF. Scanned PDFs need OCR before import."
        )
    return text


def parse_po_shipping_rows(text: str) -> list[POShippingRow]:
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


def compare_po_shipping_rows(
    rows: Iterable[POShippingRow],
) -> list[POShippingComparison]:
    rows = list(rows)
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
        elif existing.shipping_date is None and row.shipping_date is not None:
            deduped[key] = row
    return list(deduped.values())


def _normalize_line(line: str) -> str:
    return " ".join(line.strip().split())


def _clean_po_number(value: str) -> str:
    return value.strip().strip("#:;,").upper()


def _normalize_match_text(value: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", value.upper())


def _looks_like_year(value: str) -> bool:
    return bool(re.fullmatch(r"20\d{2}", value))


def _rewind(pdf_file: BinaryIO) -> None:
    try:
        pdf_file.seek(0)
    except (AttributeError, OSError):
        pass

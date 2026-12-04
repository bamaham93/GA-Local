"""Explain and validate the quantities shown on EBMS's Count tab.

The export is a paged report with repeated headers.  It cannot be read safely
by matching columns, so the importer scans its cells for a product ID followed
by the seven Count-tab quantities.
"""

from __future__ import annotations

import csv
import io
import re
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation


HEADER_WORDS = {
    "incoming",
    "outgoing",
    "product id",
    "descriptions 1 & 2",
    "count",
    "ordered",
    "received",
    "shipped",
    "net ordered",
    "on hand",
    "physical count:",
    "totals",
}
TOTAL_LABELS = (
    "Processed",
    "Ordered in",
    "Received",
    "Ordered out",
    "Shipped",
    "Net ordered",
    "On hand",
)
NUMBER_PATTERN = re.compile(r"^-?(\d+\.?\d*|\.\d+)$")


def to_number(value: str) -> Decimal | None:
    """Parse an EBMS quantity, including commas and accounting negatives."""
    text = str(value or "").strip().replace(",", "")
    negative = text.startswith("(") and text.endswith(")")
    if negative:
        text = text[1:-1]
    if not NUMBER_PATTERN.match(text):
        return None
    try:
        number = Decimal(text)
    except InvalidOperation:
        return None
    return -number if negative else number


def format_quantity(value: Decimal) -> str:
    text = format(value.normalize(), "f")
    return "0" if text in {"", "-0"} else text


@dataclass(frozen=True)
class InventoryCountRow:
    product_id: str
    description: str
    processed: Decimal
    ordered_in: Decimal
    received: Decimal
    ordered_out: Decimal
    shipped: Decimal
    net_ordered: Decimal
    on_hand: Decimal

    @property
    def open_purchase_orders(self) -> Decimal:
        return self.ordered_in - self.received

    @property
    def open_sales_orders(self) -> Decimal:
        return self.ordered_out - self.shipped

    @property
    def calculated_on_hand(self) -> Decimal:
        return self.processed + self.received - self.shipped

    @property
    def calculated_net_ordered(self) -> Decimal:
        return self.processed + self.ordered_in - self.ordered_out

    def as_flow_data(self) -> dict[str, str]:
        """Safe string values used by the client-side accessible SVG renderer."""
        return {
            "product_id": self.product_id,
            "processed": format_quantity(self.processed),
            "ordered_in": format_quantity(self.ordered_in),
            "received": format_quantity(self.received),
            "ordered_out": format_quantity(self.ordered_out),
            "shipped": format_quantity(self.shipped),
            "net_ordered": format_quantity(self.net_ordered),
            "on_hand": format_quantity(self.on_hand),
        }


@dataclass(frozen=True)
class CountFinding:
    severity: str
    code: str
    headline: str
    look_for: tuple[str, ...]


@dataclass
class ParseResult:
    rows: list[InventoryCountRow] = field(default_factory=list)
    totals: tuple[Decimal, ...] | None = None
    warnings: list[str] = field(default_factory=list)

    @property
    def totals_match(self) -> bool | None:
        if self.totals is None:
            return None
        return self.imported_totals == self.totals

    @property
    def imported_totals(self) -> tuple[Decimal, ...]:
        return tuple(
            sum(getattr(row, field) for row in self.rows)
            for field in (
                "processed",
                "ordered_in",
                "received",
                "ordered_out",
                "shipped",
                "net_ordered",
                "on_hand",
            )
        )


def _tokens(text: str) -> list[str]:
    delimiter = "\t" if "\t" in text[:5000] else ","
    tokens: list[str] = []
    for record in csv.reader(io.StringIO(text), delimiter=delimiter):
        tokens.extend(cell.strip() for cell in record if cell.strip())
    return tokens


def parse_inventory_count_export(text: str) -> ParseResult:
    """Parse the paged EBMS Count export as a stream of non-empty cells."""
    tokens = _tokens(text)
    result = ParseResult()
    totals_seen: list[tuple[Decimal, ...]] = []
    seen_product_ids: set[str] = set()
    last_text: str | None = None
    index = 0

    while index < len(tokens):
        token = tokens[index]
        normalized = token.lower()

        if normalized == "totals":
            quantities: list[Decimal] = []
            next_index = index + 1
            while next_index < len(tokens) and len(quantities) < 7:
                quantity = to_number(tokens[next_index])
                if quantity is None:
                    break
                quantities.append(quantity)
                next_index += 1
            if len(quantities) == 7:
                totals_seen.append(tuple(quantities))
            else:
                result.warnings.append(
                    "Found a Totals block without all seven quantities; it was ignored."
                )
            index, last_text = next_index, None
            continue

        if normalized in HEADER_WORDS:
            index += 1
            continue

        if to_number(token) is None:
            last_text = token
            index += 1
            continue

        next_index = index
        while next_index < len(tokens) and to_number(tokens[next_index]) is not None:
            next_index += 1
        quantities = [to_number(value) for value in tokens[index:next_index]]

        if len(quantities) == 7 and last_text:
            product_id, row_values = last_text, quantities
        elif len(quantities) == 8:
            product_id, row_values = tokens[index], quantities[1:]
        else:
            nearby = tokens[index - 1] if index else "the start of the file"
            result.warnings.append(
                f"Skipped an unexpected run of {len(quantities)} numbers near {nearby!r}."
            )
            index, last_text = next_index, None
            continue

        description_parts: list[str] = []
        while (
            len(description_parts) < 2
            and next_index < len(tokens)
            and to_number(tokens[next_index]) is None
            and tokens[next_index].lower() not in HEADER_WORDS
            and not (
                next_index + 1 < len(tokens)
                and to_number(tokens[next_index + 1]) is not None
            )
        ):
            description_parts.append(tokens[next_index])
            next_index += 1

        key = product_id.casefold().strip()
        if key in seen_product_ids:
            result.warnings.append(
                f"Product {product_id!r} appeared more than once; only the first row was used."
            )
        else:
            seen_product_ids.add(key)
            result.rows.append(
                InventoryCountRow(
                    str(product_id).strip(),
                    " / ".join(description_parts),
                    *row_values,
                )
            )
        index, last_text = next_index, None

    if not totals_seen:
        result.warnings.append(
            "The report's Totals block could not be found, so import completeness could not be verified."
        )
    else:
        if len(set(totals_seen)) > 1:
            result.warnings.append(
                "The file has different Totals blocks; the first one was used for reconciliation."
            )
        result.totals = totals_seen[0]
        mismatches = [
            f"{label} (report {format_quantity(report_total)}, imported {format_quantity(imported_total)})"
            for label, imported_total, report_total in zip(
                TOTAL_LABELS,
                result.imported_totals,
                result.totals,
            )
            if imported_total != report_total
        ]
        if mismatches:
            result.warnings.append(
                "Imported rows do not add up to the report's Totals, so the file may be incomplete "
                "or partly unparsed: "
                + "; ".join(mismatches)
                + "."
            )
    return result


def make_manual_row(
    *,
    product_id: str,
    processed: Decimal,
    ordered_in: Decimal,
    received: Decimal,
    ordered_out: Decimal,
    shipped: Decimal,
    net_ordered: Decimal,
    on_hand: Decimal,
) -> InventoryCountRow:
    return InventoryCountRow(
        product_id=(product_id or "").strip(),
        description="",
        processed=processed,
        ordered_in=ordered_in,
        received=received,
        ordered_out=ordered_out,
        shipped=shipped,
        net_ordered=net_ordered,
        on_hand=on_hand,
    )


def check_inventory_count_row(row: InventoryCountRow) -> list[CountFinding]:
    """Return the plain-language checks that apply to one Count-tab row."""
    if (
        row.on_hand != row.calculated_on_hand
        or row.net_ordered != row.calculated_net_ordered
    ):
        return [
            CountFinding(
                severity="error",
                code="MATH_MISMATCH",
                headline="These numbers do not reconcile with each other.",
                look_for=(
                    "Likely an import or column problem, or an edited export. Compare this product with its Count tab.",
                ),
            )
        ]

    label = row.product_id or "this product"
    pending_in = row.open_purchase_orders
    findings: list[CountFinding] = []
    primary: CountFinding | None = None
    shipped_line = (
        f"Unprocessed invoice(s) with a combined {format_quantity(row.shipped)} of "
        f"{label} marked shipped. The red triangle on the Count tab shows them."
    )

    if row.on_hand < 0 and pending_in >= -row.on_hand:
        primary = CountFinding(
            severity="attention",
            code="NEGATIVE_COVERED",
            headline=(
                f"On hand is {format_quantity(row.on_hand)}: "
                f"{format_quantity(-row.on_hand)} shipped on invoices were never received into stock, "
                "and an open PO covers it."
            ),
            look_for=(
                shipped_line
                + f" {format_quantity(-row.on_hand)} of those have not been received yet, so the customer cannot have them yet.",
                f"Open PO(s) with a combined {format_quantity(pending_in)} ordered and not yet received. "
                f"On hand becomes {format_quantity(row.on_hand + pending_in)} once they arrive.",
            ),
        )
    elif row.on_hand < 0:
        po_line = (
            f"Open PO(s) with a combined {format_quantity(pending_in)} not yet received. That is not enough to cover it."
            if pending_in > 0
            else "No open PO covers this. Check for a receipt that was never entered, or a miscount."
        )
        primary = CountFinding(
            severity="error",
            code="NEGATIVE_UNCOVERED",
            headline=f"On hand is {format_quantity(row.on_hand)} and open POs do not cover it.",
            look_for=(shipped_line, po_line),
        )
    elif row.net_ordered < 0:
        primary = CountFinding(
            severity="attention",
            code="SHORTFALL",
            headline=(
                f"Net ordered is {format_quantity(row.net_ordered)}: orders exceed what is counted plus incoming."
            ),
            look_for=(
                f"Sales order(s) with a combined {format_quantity(row.open_sales_orders)} ordered and not yet shipped.",
                f"Open PO(s) with a combined {format_quantity(pending_in)} not yet received.",
                f"Short by {format_quantity(-row.net_ordered)} even after incoming POs, so more needs ordering.",
            ),
        )
    elif row.processed != row.on_hand:
        checks: list[str] = []
        if row.shipped:
            checks.append(
                shipped_line
                + " If one is under the company name, it may be a set tag: stock physically here but held for a set."
            )
        if row.received:
            checks.append(
                f"Unprocessed receipt(s) with a combined {format_quantity(row.received)} of {label}."
            )
        primary = CountFinding(
            severity="note",
            code="UNPROCESSED",
            headline=(
                f"Processed is {format_quantity(row.processed)}, on hand is {format_quantity(row.on_hand)}: "
                "the difference is from unprocessed documents."
            ),
            look_for=tuple(checks),
        )

    if primary:
        if row.net_ordered < 0 and primary.code in {"NEGATIVE_COVERED", "UNPROCESSED"}:
            primary = CountFinding(
                severity="attention" if primary.severity == "note" else primary.severity,
                code=primary.code,
                headline=primary.headline,
                look_for=primary.look_for
                + (
                    f"Net ordered is still {format_quantity(row.net_ordered)}: short by {format_quantity(-row.net_ordered)} even after the PO.",
                ),
            )
        findings.append(primary)

    oddities: list[str] = []
    if row.shipped > row.ordered_out:
        oddities.append(
            f"Shipped ({format_quantity(row.shipped)}) is more than ordered out ({format_quantity(row.ordered_out)})."
        )
    if row.received > row.ordered_in:
        oddities.append(
            f"Received ({format_quantity(row.received)}) is more than ordered in ({format_quantity(row.ordered_in)})."
        )
    if oddities:
        findings.append(
            CountFinding(
                severity="attention",
                code="ODDITY",
                headline=" ".join(oddities),
                look_for=("Check the invoice and PO lines for edits, returns, or reversals.",),
            )
        )
    return findings


def run_inventory_count_checks(rows: list[InventoryCountRow]) -> list[CountFinding]:
    findings = [finding for row in rows for finding in check_inventory_count_row(row)]
    severity_order = {"error": 0, "attention": 1, "note": 2}
    return sorted(findings, key=lambda finding: (severity_order[finding.severity], finding.code))


def plain_text_explanation(row: InventoryCountRow) -> str:
    """Return a paste-ready explanation for an individual Count-tab product."""
    lines = [row.product_id or "This product", "", "How the numbers fit"]
    lines.extend(
        (
            f"- On hand: {format_quantity(row.processed)} processed + {format_quantity(row.received)} received (unprocessed) - {format_quantity(row.shipped)} shipped (unprocessed) = {format_quantity(row.on_hand)}",
            f"- Net ordered: {format_quantity(row.processed)} processed + {format_quantity(row.ordered_in)} ordered in - {format_quantity(row.ordered_out)} ordered out = {format_quantity(row.net_ordered)}",
        )
    )
    if row.open_purchase_orders:
        lines.append(
            f"- Still to arrive on open POs: {format_quantity(row.open_purchase_orders)}"
        )
    if row.open_sales_orders:
        lines.append(
            f"- On open sales orders, not yet shipped: {format_quantity(row.open_sales_orders)}"
        )

    findings = check_inventory_count_row(row)
    if not findings:
        lines.extend(
            ("", "Nothing unusual. Processed and on hand agree, and orders are covered.")
        )
    for finding in findings:
        lines.extend(("", finding.headline, "What to check next"))
        lines.extend(f"- {item}" for item in finding.look_for)
    return "\n".join(lines)


def flow_caption(row: InventoryCountRow, findings: list[CountFinding]) -> str:
    if any(finding.code == "NEGATIVE_COVERED" for finding in findings):
        return (
            f"EBMS shows {format_quantity(row.on_hand)} on hand. The open PO will bring it to "
            f"{format_quantity(row.on_hand + row.open_purchase_orders)} when it is received."
        )
    if any(finding.code == "NEGATIVE_UNCOVERED" for finding in findings):
        return "The negative on-hand value is drawn as zero because stock cannot physically be below zero."
    if row.processed != row.on_hand:
        return "The difference between Processed and On Hand comes from unprocessed receipts or invoices."
    return "Processed stock and On Hand agree. Open orders are shown separately because they have not happened yet."


def summarize_findings(rows: list[InventoryCountRow]) -> dict[str, int]:
    return dict(Counter(finding.code for row in rows for finding in check_inventory_count_row(row)))


import csv
import re
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation

from .models import CategoryRevenue, MonthlyRevenue


DATE_RANGE_RE = re.compile(
    r"(?P<start>\d{1,2}/\d{1,2}/\d{4})\s+to\s+(?P<end>\d{1,2}/\d{1,2}/\d{4})"
)


@dataclass(frozen=True)
class RevenueImportValue:
    year: int
    month: int
    category: str
    amount: Decimal


def _parse_month(value):
    match = DATE_RANGE_RE.search((value or "").strip())
    if not match:
        return None
    parsed = datetime.strptime(match.group("start"), "%m/%d/%Y").date()
    return parsed.year, parsed.month


def _parse_money(value):
    cleaned = (value or "").strip().replace("$", "").replace(",", "")
    if cleaned in {"", "-"}:
        return Decimal("0.00")
    if cleaned.startswith("(") and cleaned.endswith(")"):
        cleaned = "-" + cleaned[1:-1]
    try:
        return Decimal(cleaned).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None


def _parse_category(value):
    category = (value or "").strip()
    if not category:
        return ""
    category = re.sub(r"\s*:\s*\(?-?\d+(?:\.\d+)?%\)?\s*$", "", category)
    category = re.sub(r"\s+-\s+[^-]+$", "", category)
    return category.strip()


def parse_manager_sales_summary_csv(file_obj):
    text = file_obj.read()
    if isinstance(text, bytes):
        text = text.decode("utf-8-sig")

    values = []
    seen = set()
    reader = csv.reader(text.splitlines())
    for row in reader:
        if len(row) < 9:
            continue

        current_month = _parse_month(row[0])
        previous_month = _parse_month(row[2])
        category = _parse_category(row[4])
        current_amount = _parse_money(row[5])
        previous_amount = _parse_money(row[7])
        if not category or not current_month or not previous_month:
            continue
        if current_amount is None or previous_amount is None:
            continue

        row_key = (current_month, previous_month, category)
        if row_key in seen:
            continue
        seen.add(row_key)
        values.append(RevenueImportValue(*previous_month, category, previous_amount))
        values.append(RevenueImportValue(*current_month, category, current_amount))

    if not values:
        raise ValueError("No category revenue rows were found in that CSV.")

    return values


def _roll_up_monthly_total(store, year, month):
    month_fields = [field for field, _label in MonthlyRevenue.MONTH_FIELDS]
    total = sum(
        CategoryRevenue.objects.filter(
            store=store,
            year=year,
            month=month,
        ).values_list("amount", flat=True),
        Decimal("0.00"),
    )
    record, _created = MonthlyRevenue.objects.get_or_create(store=store, year=year)
    field = month_fields[month - 1]
    setattr(record, field, total)
    record.save(update_fields=[field, "updated_at"])


def save_revenue_import(store, values):
    saved = []
    affected_months = set()

    for value in values:
        record, _created = CategoryRevenue.objects.update_or_create(
            store=store,
            year=value.year,
            month=value.month,
            category=value.category,
            defaults={"amount": value.amount},
        )
        saved.append(record)
        affected_months.add((value.year, value.month))

    for year, month in affected_months:
        _roll_up_monthly_total(store, year, month)

    return saved

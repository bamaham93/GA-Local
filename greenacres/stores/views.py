import json
from datetime import date, datetime
from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import render
from django.utils import timezone

from maintenance.forms import ManagementDatabaseBackupForm

from .decorators import management_required
from .forms import MonthlyRevenueForm, RevenueImportForm
from .helpers import get_default_store, get_user_stores
from .models import CategoryRevenue, MonthlyRevenue
from .revenue_import import parse_manager_sales_summary_csv, save_revenue_import


@management_required
def management_dashboard(request):
    """
    Minimal management-only landing page.

    Protected server-side by ``@management_required``; only members of the
    "Management" Django group can reach this view.  All others are either
    redirected to login (unauthenticated) or receive 403 (authenticated
    non-management users).
    """
    return render(
        request,
        "management/dashboard.html",
        {
            "title": "Management Dashboard",
            "backup_form": ManagementDatabaseBackupForm(),
            "backup_recipient": getattr(settings, "BACKUP_EMAIL_RECIPIENT", "").strip(),
        },
    )


def _money(value):
    if value is None:
        return Decimal("0")
    return value


def _pct_change(current, previous):
    current = _money(current)
    previous = _money(previous)
    if previous == 0:
        return None
    return ((current - previous) / previous) * 100


def _serialize_decimal(value):
    if value is None:
        return None
    return float(value)


def _month_start(year, month):
    return date(year, month, 1)


def _shift_month(month_date, offset):
    month_index = month_date.year * 12 + month_date.month - 1 + offset
    return date(month_index // 12, month_index % 12 + 1, 1)


def _parse_month_param(value):
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m").date().replace(day=1)
    except (TypeError, ValueError):
        return None


def _month_value(record, month):
    if not record:
        return None
    field = MonthlyRevenue.MONTH_FIELDS[month - 1][0]
    return getattr(record, field)


def _iter_months(start_month, end_month):
    current = start_month
    while current <= end_month:
        yield current
        current = _shift_month(current, 1)


def _month_label(month):
    return MonthlyRevenue.MONTH_FIELDS[month - 1][1]


def _ensure_current_year_records(stores):
    current_year = timezone.localdate().year
    for store in stores:
        MonthlyRevenue.objects.get_or_create(store=store, year=current_year)
    return current_year


def _select_store(request, stores):
    store_id = request.POST.get("store") or request.GET.get("store")
    if store_id:
        selected = stores.filter(pk=store_id).first()
        if selected:
            return selected
        if request.method == "POST":
            raise PermissionDenied

    default_store = get_default_store(request.user)
    if default_store and stores.filter(pk=default_store.pk).exists():
        return default_store

    return stores.first()


def _select_year(request, selected_store, current_year):
    requested_year = request.POST.get("year") or request.GET.get("year")
    available_years = list(
        MonthlyRevenue.objects.filter(store=selected_store)
        .values_list("year", flat=True)
        .distinct()
        .order_by("-year")
    )
    if current_year not in available_years:
        available_years.insert(0, current_year)

    if requested_year:
        try:
            requested_year = int(requested_year)
        except (TypeError, ValueError):
            requested_year = current_year
        if requested_year in available_years:
            return requested_year, available_years

    return current_year, available_years


def _select_month_range(request):
    today = timezone.localdate()
    default_end = _month_start(today.year, today.month)
    default_start = _shift_month(default_end, -11)

    start_month = _parse_month_param(request.GET.get("start_month")) or default_start
    end_month = _parse_month_param(request.GET.get("end_month")) or default_end
    if start_month > end_month:
        start_month, end_month = end_month, start_month

    return start_month, end_month


def _category_options(store):
    return list(
        CategoryRevenue.objects.filter(store=store)
        .values_list("category", flat=True)
        .distinct()
        .order_by("category")
    )


def _select_categories(request, categories):
    if not categories:
        return []
    selected = request.GET.getlist("categories")
    if not selected:
        return categories
    valid = [category for category in selected if category in categories]
    return valid or categories


def _category_totals(store, selected_categories):
    if not selected_categories:
        return {}
    totals = {}
    rows = CategoryRevenue.objects.filter(
        store=store,
        category__in=selected_categories,
    ).values_list("year", "month", "amount")
    for year, month, amount in rows:
        key = (year, month)
        totals[key] = totals.get(key, Decimal("0")) + amount
    return totals


def _revenue_value(records_by_year, category_totals, year, month):
    if category_totals:
        return category_totals.get((year, month))
    return _month_value(records_by_year.get(year), month)


def _annual_total(records_by_year, category_totals, year):
    return sum(
        (_money(_revenue_value(records_by_year, category_totals, year, month)))
        for month in range(1, 13)
    )


def _build_revenue_context(
    record,
    all_records,
    selected_store,
    start_month,
    end_month,
    selected_categories,
):
    month_fields = MonthlyRevenue.MONTH_FIELDS
    current_month_index = timezone.localdate().month
    previous_record = all_records.filter(year=record.year - 1).first()
    records_by_year = {annual_record.year: annual_record for annual_record in all_records}
    category_totals = _category_totals(selected_store, selected_categories)

    month_rows = []
    current_ytd = Decimal("0")
    previous_ytd = Decimal("0")

    for index, (field, label) in enumerate(month_fields, start=1):
        current_value = _revenue_value(
            records_by_year,
            category_totals,
            record.year,
            index,
        )
        previous_value = _revenue_value(
            records_by_year,
            category_totals,
            record.year - 1,
            index,
        )
        current_amount = _money(current_value)
        previous_amount = _money(previous_value)
        variance = current_amount - previous_amount

        if index <= current_month_index:
            current_ytd += current_amount
            previous_ytd += previous_amount

        month_rows.append(
            {
                "label": label,
                "current": current_value,
                "previous": previous_value,
                "variance": variance,
                "percent": _pct_change(current_amount, previous_amount),
            }
        )

    range_rows = []
    range_previous_total = Decimal("0")
    range_current_total = Decimal("0")
    range_labels = []
    range_previous_values = []
    range_current_values = []

    for month_date in _iter_months(start_month, end_month):
        previous_month_date = _shift_month(month_date, -12)
        current_value = _revenue_value(
            records_by_year,
            category_totals,
            month_date.year,
            month_date.month,
        )
        previous_value = _revenue_value(
            records_by_year,
            category_totals,
            previous_month_date.year,
            previous_month_date.month,
        )
        current_amount = _money(current_value)
        previous_amount = _money(previous_value)
        variance = current_amount - previous_amount

        range_current_total += current_amount
        range_previous_total += previous_amount
        range_labels.append(month_date.strftime("%b %Y"))
        range_previous_values.append(_serialize_decimal(previous_value))
        range_current_values.append(_serialize_decimal(current_value))
        range_rows.append(
            {
                "label": month_date.strftime("%b %Y"),
                "previous_label": previous_month_date.strftime("%b %Y"),
                "previous": previous_value,
                "current": current_value,
                "variance": variance,
                "percent": _pct_change(current_amount, previous_amount),
            }
        )

    annual_rows = []
    years = set(all_records.values_list("year", flat=True))
    years.update(year for year, _month in category_totals)
    for year in years:
        annual_total = _annual_total(records_by_year, category_totals, year)
        annual_rows.append(
            {
                "year": year,
                "total": annual_total,
                "rank": None,
                "is_selected": year == record.year,
            }
        )
    annual_rows.sort(key=lambda row: row["total"], reverse=True)
    for rank, row in enumerate(annual_rows, start=1):
        row["rank"] = rank
    annual_rows.sort(key=lambda row: row["year"], reverse=True)

    annual_chart_rows = sorted(annual_rows, key=lambda row: row["year"])
    best_month = max(month_rows, key=lambda row: _money(row["current"]))
    worst_month = min(month_rows, key=lambda row: _money(row["current"]))
    annual_total = _annual_total(records_by_year, category_totals, record.year)
    previous_annual_total = _annual_total(
        records_by_year,
        category_totals,
        record.year - 1,
    )

    return {
        "month_rows": month_rows,
        "annual_rows": annual_rows,
        "annual_total": annual_total,
        "previous_annual_total": previous_annual_total if previous_record or category_totals else None,
        "annual_variance": annual_total - previous_annual_total,
        "annual_percent": _pct_change(
            annual_total,
            previous_annual_total,
        ),
        "current_ytd": current_ytd,
        "previous_ytd": previous_ytd if previous_record or category_totals else None,
        "ytd_variance": current_ytd - previous_ytd,
        "ytd_percent": _pct_change(current_ytd, previous_ytd),
        "ytd_month_label": month_fields[current_month_index - 1][1],
        "previous_year": record.year - 1,
        "range_start_month": start_month.strftime("%Y-%m"),
        "range_end_month": end_month.strftime("%Y-%m"),
        "range_rows": range_rows,
        "range_previous_total": range_previous_total,
        "range_current_total": range_current_total,
        "range_variance": range_current_total - range_previous_total,
        "range_percent": _pct_change(range_current_total, range_previous_total),
        "best_month": best_month,
        "worst_month": worst_month,
        "chart_data_json": json.dumps(
            {
                "monthLabels": range_labels,
                "currentMonthly": range_current_values,
                "previousMonthly": range_previous_values,
                "annualLabels": [row["year"] for row in annual_chart_rows],
                "annualTotals": [
                    _serialize_decimal(row["total"]) for row in annual_chart_rows
                ],
                "currentYear": record.year,
                "previousYear": record.year - 1,
                "rangeStart": start_month.strftime("%b %Y"),
                "rangeEnd": end_month.strftime("%b %Y"),
            }
        ),
    }


@management_required
def revenue_dashboard(request):
    stores = get_user_stores(request.user)
    current_year = _ensure_current_year_records(stores)
    selected_store = _select_store(request, stores)

    if selected_store is None:
        return render(
            request,
            "management/revenue_dashboard.html",
            {
                "title": "Revenue Dashboard",
                "stores": stores,
                "selected_store": None,
            },
        )

    selected_year, available_years = _select_year(request, selected_store, current_year)
    start_month, end_month = _select_month_range(request)
    record, _created = MonthlyRevenue.objects.get_or_create(
        store=selected_store,
        year=selected_year,
    )
    import_form = RevenueImportForm()

    if request.method == "POST":
        if request.POST.get("action") == "add_year":
            try:
                new_year = int(request.POST.get("new_year", ""))
            except ValueError:
                new_year = None

            if new_year is None or not 2000 <= new_year <= 2100:
                messages.error(request, "Enter a valid year between 2000 and 2100.")
                form = MonthlyRevenueForm(instance=record)
            else:
                record, _created = MonthlyRevenue.objects.get_or_create(
                    store=selected_store,
                    year=new_year,
                )
                selected_year = new_year
                messages.success(request, f"{new_year} is ready for revenue entry.")
                form = MonthlyRevenueForm(instance=record)
        elif request.POST.get("action") == "import_csv":
            import_form = RevenueImportForm(request.POST, request.FILES)
            form = MonthlyRevenueForm(instance=record)
            if import_form.is_valid():
                try:
                    values = parse_manager_sales_summary_csv(
                        import_form.cleaned_data["csv_file"]
                    )
                except ValueError as exc:
                    messages.error(request, str(exc))
                else:
                    saved = save_revenue_import(selected_store, values)
                    imported_months = sorted(
                        {
                            f"{_month_label(item.month)} {item.year}"
                            for item in saved
                        }
                    )
                    messages.success(
                        request,
                        f"Imported {len(saved)} category rows for {', '.join(imported_months)}.",
                    )
                    record = MonthlyRevenue.objects.get(
                        store=selected_store,
                        year=selected_year,
                    )
        else:
            form = MonthlyRevenueForm(request.POST, instance=record)
            if form.is_valid():
                form.save()
                messages.success(request, "Revenue saved.")
            else:
                messages.error(
                    request,
                    "Revenue could not be saved. Check the values below.",
                )
    else:
        form = MonthlyRevenueForm(instance=record)

    all_records = MonthlyRevenue.objects.filter(store=selected_store).order_by("-year")
    available_years = list(
        all_records.values_list("year", flat=True).distinct().order_by("-year")
    )
    category_options = _category_options(selected_store)
    selected_categories = _select_categories(request, category_options)
    context = {
        "title": "Revenue Dashboard",
        "stores": stores,
        "selected_store": selected_store,
        "selected_year": selected_year,
        "available_years": available_years,
        "form": form,
        "import_form": import_form,
        "record": record,
        "month_fields": MonthlyRevenue.MONTH_FIELDS,
        "category_options": category_options,
        "selected_categories": selected_categories,
    }
    context.update(
        _build_revenue_context(
            record,
            all_records,
            selected_store,
            start_month,
            end_month,
            selected_categories,
        )
    )
    return render(request, "management/revenue_dashboard.html", context)


import json
from decimal import Decimal

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import render
from django.utils import timezone

from .decorators import management_required
from .forms import MonthlyRevenueForm
from .helpers import get_default_store, get_user_stores
from .models import MonthlyRevenue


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
        {"title": "Management Dashboard"},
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


def _build_revenue_context(record, all_records):
    month_fields = MonthlyRevenue.MONTH_FIELDS
    current_month_index = timezone.localdate().month
    previous_record = all_records.filter(year=record.year - 1).first()

    month_rows = []
    current_ytd = Decimal("0")
    previous_ytd = Decimal("0")
    chart_labels = []
    current_chart_values = []
    previous_chart_values = []

    for index, (field, label) in enumerate(month_fields, start=1):
        current_value = getattr(record, field)
        previous_value = getattr(previous_record, field) if previous_record else None
        current_amount = _money(current_value)
        previous_amount = _money(previous_value)
        variance = current_amount - previous_amount

        if index <= current_month_index:
            current_ytd += current_amount
            previous_ytd += previous_amount

        chart_labels.append(label)
        current_chart_values.append(_serialize_decimal(current_value))
        previous_chart_values.append(_serialize_decimal(previous_value))
        month_rows.append(
            {
                "label": label,
                "current": current_value,
                "previous": previous_value,
                "variance": variance,
                "percent": _pct_change(current_amount, previous_amount),
            }
        )

    annual_rows = []
    for annual_record in all_records:
        annual_total = annual_record.annual_total
        annual_rows.append(
            {
                "year": annual_record.year,
                "total": annual_total,
                "rank": None,
                "is_selected": annual_record.year == record.year,
            }
        )
    annual_rows.sort(key=lambda row: row["total"], reverse=True)
    for rank, row in enumerate(annual_rows, start=1):
        row["rank"] = rank
    annual_rows.sort(key=lambda row: row["year"], reverse=True)

    annual_chart_rows = sorted(annual_rows, key=lambda row: row["year"])
    best_month = max(month_rows, key=lambda row: _money(row["current"]))
    worst_month = min(month_rows, key=lambda row: _money(row["current"]))

    return {
        "month_rows": month_rows,
        "annual_rows": annual_rows,
        "annual_total": record.annual_total,
        "previous_annual_total": previous_record.annual_total if previous_record else None,
        "annual_variance": record.annual_total - (previous_record.annual_total if previous_record else 0),
        "annual_percent": _pct_change(
            record.annual_total,
            previous_record.annual_total if previous_record else 0,
        ),
        "current_ytd": current_ytd,
        "previous_ytd": previous_ytd if previous_record else None,
        "ytd_variance": current_ytd - previous_ytd,
        "ytd_percent": _pct_change(current_ytd, previous_ytd),
        "ytd_month_label": month_fields[current_month_index - 1][1],
        "previous_year": record.year - 1,
        "best_month": best_month,
        "worst_month": worst_month,
        "chart_data_json": json.dumps(
            {
                "monthLabels": chart_labels,
                "currentMonthly": current_chart_values,
                "previousMonthly": previous_chart_values,
                "annualLabels": [row["year"] for row in annual_chart_rows],
                "annualTotals": [
                    _serialize_decimal(row["total"]) for row in annual_chart_rows
                ],
                "currentYear": record.year,
                "previousYear": record.year - 1,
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
    record, _created = MonthlyRevenue.objects.get_or_create(
        store=selected_store,
        year=selected_year,
    )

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
    context = {
        "title": "Revenue Dashboard",
        "stores": stores,
        "selected_store": selected_store,
        "selected_year": selected_year,
        "available_years": available_years,
        "form": form,
        "record": record,
        "month_fields": MonthlyRevenue.MONTH_FIELDS,
    }
    context.update(_build_revenue_context(record, all_records))
    return render(request, "management/revenue_dashboard.html", context)


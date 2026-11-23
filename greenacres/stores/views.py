import json
from datetime import date, datetime
from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import render
from django.utils import timezone

try:
    from maintenance.forms import ManagementDatabaseBackupForm
except ImportError:  # Compatible with checkouts before the backup form landed.
    ManagementDatabaseBackupForm = None

from .decorators import management_required
from .forms import MonthlyRevenueForm, RevenueImportForm
from .helpers import get_default_store, get_user_stores
from .models import (
    CategoryRevenue,
    MonthlyRevenue,
    TimeCardBatch,
    TimeCardEmployee,
    TimeCardEntry,
)
from .revenue_import import parse_manager_sales_summary_csv, save_revenue_import
from .timecards import calculated_hours, flags_for, parse_time_card_text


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
            "backup_form": (
                ManagementDatabaseBackupForm() if ManagementDatabaseBackupForm else None
            ),
            "backup_recipient": getattr(settings, "BACKUP_EMAIL_RECIPIENT", "").strip(),
        },
    )


def _selected_time_card_batch(request):
    batch_id = request.POST.get("batch_id") or request.GET.get("batch")
    if batch_id:
        return TimeCardBatch.objects.filter(pk=batch_id).first()
    return TimeCardBatch.objects.first()


def _decorate_time_card_entries(entries):
    for entry in entries:
        entry.flags = flags_for(entry)
        entry.calculated_hours = calculated_hours(entry)
        entry.corrected_hours = entry.calculated_hours or entry.reported_hours
    return entries


def _time_card_context(batch, agenda_mode="shifts"):
    entries = list(batch.entries.select_related("employee")) if batch else []
    _decorate_time_card_entries(entries)
    employee_totals = {}
    dated_entries = {}
    for entry in entries:
        if entry.corrected_hours is not None:
            employee_totals[entry.employee_name or "Unassigned"] = (
                employee_totals.get(entry.employee_name or "Unassigned", Decimal("0"))
                + entry.corrected_hours
            )
        if entry.work_date:
            dated_entries.setdefault(entry.work_date, []).append(entry)
    total_calculated = sum(
        (entry.calculated_hours or Decimal("0") for entry in entries), Decimal("0")
    )
    total_corrected = sum(
        (entry.corrected_hours or Decimal("0") for entry in entries), Decimal("0")
    )
    present_employee_ids = {entry.employee_id for entry in entries if entry.employee_id}
    present_employee_names = {
        entry.employee_name.strip().casefold()
        for entry in entries
        if entry.employee_name.strip()
    }
    missing_roster_employees = [
        employee
        for employee in TimeCardEmployee.objects.filter(active=True)
        if employee.pk not in present_employee_ids
        and employee.name.strip().casefold() not in present_employee_names
    ]
    return {
        "batch": batch,
        "batches": TimeCardBatch.objects.all()[:30],
        "entries": entries,
        "employee_totals": sorted(employee_totals.items()),
        "agenda_days": sorted(dated_entries.items()),
        "agenda_mode": agenda_mode,
        "active_employees": TimeCardEmployee.objects.filter(active=True),
        "missing_roster_employees": missing_roster_employees,
        "total_calculated": total_calculated,
        "total_corrected": total_corrected,
        "reviewed_count": sum(entry.reviewed for entry in entries),
        "missing_count": sum(
            any("Missing" in flag for flag in entry.flags) for entry in entries
        ),
    }


@management_required
def time_card_hours(request):
    """Django implementation of the existing CrewClock review workflow."""
    batch = _selected_time_card_batch(request)
    if request.method == "POST":
        action = request.POST.get("action")
        delete_entry_id = request.POST.get("delete_entry_id")
        if batch and delete_entry_id:
            batch.entries.filter(pk=delete_entry_id).delete()
        elif action == "add_employee":
            employee_name = request.POST.get("employee_name", "").strip()
            employee_code = request.POST.get("employee_code", "").strip()
            if not employee_name:
                messages.error(request, "Enter an employee name before adding them.")
            elif TimeCardEmployee.objects.filter(name__iexact=employee_name).exists():
                messages.info(
                    request, f"{employee_name} is already on the employee roster."
                )
            else:
                TimeCardEmployee.objects.create(
                    name=employee_name,
                    employee_code=employee_code or None,
                )
                messages.success(
                    request, f"Added {employee_name} to the active employee roster."
                )
        elif action == "deactivate_employee":
            employee = TimeCardEmployee.objects.filter(
                pk=request.POST.get("employee_id"), active=True
            ).first()
            if employee:
                employee.active = False
                employee.save(update_fields=["active", "updated_at"])
                messages.success(
                    request, f"{employee.name} is no longer an active employee."
                )
        elif action == "import_pdf":
            uploaded = request.FILES.get("pdf_file")
            if not uploaded or not uploaded.name.lower().endswith(".pdf"):
                messages.error(
                    request, "Choose a Manager Time Card Review PDF to import."
                )
            else:
                try:
                    from pypdf import PdfReader

                    reader = PdfReader(uploaded)
                    parsed = parse_time_card_text(
                        "\n".join(page.extract_text() or "" for page in reader.pages)
                    )
                except Exception as exc:
                    messages.error(request, f"The PDF could not be read: {exc}")
                    parsed = []
                if parsed:
                    batch = TimeCardBatch.objects.create(
                        source_filename=uploaded.name, created_by=request.user
                    )
                    employees = {}
                    for item in parsed:
                        employee = None
                        if item.employee_code:
                            employee, _ = TimeCardEmployee.objects.get_or_create(
                                employee_code=item.employee_code,
                                defaults={
                                    "name": item.employee_name or item.employee_code
                                },
                            )
                            if (
                                item.employee_name
                                and employee.name != item.employee_name
                            ):
                                employee.name = item.employee_name
                                employee.save(update_fields=["name", "updated_at"])
                            employees[item.employee_code] = employee
                        TimeCardEntry.objects.create(
                            batch=batch,
                            employee=employee,
                            employee_name=item.employee_name,
                            work_date=item.work_date,
                            weekday=item.weekday,
                            start_1=item.start_1,
                            end_1=item.end_1,
                            start_2=item.start_2,
                            end_2=item.end_2,
                            reported_hours=item.reported_hours,
                            sort_order=len(employees),
                        )
                    messages.success(
                        request, f"Imported {len(parsed)} time-card row(s)."
                    )
                else:
                    messages.error(request, "No time-card rows were found in that PDF.")
        elif action == "new_batch":
            batch = TimeCardBatch.objects.create(created_by=request.user)
            messages.success(request, "Started a new time-card review.")
        elif batch and action == "add_row":
            TimeCardEntry.objects.create(batch=batch, sort_order=batch.entries.count())
        elif batch and action == "clear_batch":
            batch.delete()
            batch = None
            messages.success(request, "Time-card review cleared.")
        elif batch and action == "save_entries":
            entries = list(batch.entries.all())
            for entry in entries:
                prefix = f"entry_{entry.pk}_"
                raw_date = request.POST.get(prefix + "work_date", "").strip()
                try:
                    entry.work_date = (
                        datetime.strptime(raw_date, "%Y-%m-%d").date()
                        if raw_date
                        else None
                    )
                except ValueError:
                    messages.error(request, f"{raw_date} is not a valid date.")
                    continue
                entry.employee_name = request.POST.get(
                    prefix + "employee_name", ""
                ).strip()
                entry.weekday = (
                    entry.work_date.strftime("%A") if entry.work_date else ""
                )
                for field in ("start_1", "end_1", "start_2", "end_2"):
                    setattr(entry, field, request.POST.get(prefix + field, "").strip())
                entry.reviewed = request.POST.get(prefix + "reviewed") == "on"
                entry.save()
            messages.success(request, "Time-card changes saved.")
        return render(
            request,
            "management/time_card_hours.html",
            {
                "title": "Time Card Hours",
                **_time_card_context(batch, request.POST.get("agenda_mode", "shifts")),
            },
        )
    return render(
        request,
        "management/time_card_hours.html",
        {
            "title": "Time Card Hours",
            **_time_card_context(batch, request.GET.get("agenda_mode", "shifts")),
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
    records_by_year = {
        annual_record.year: annual_record for annual_record in all_records
    }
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
        "previous_annual_total": (
            previous_annual_total if previous_record or category_totals else None
        ),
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
                        {f"{_month_label(item.month)} {item.year}" for item in saved}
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

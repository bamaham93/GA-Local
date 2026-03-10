# schedule/views.py

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import datetime, timedelta

from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from .models import CalendarEvent
from .permissions import require_staff


@dataclass(frozen=True)
class MonthCtx:
    year: int
    month: int
    first_day: datetime
    last_day_exclusive: datetime


def _month_bounds(year: int, month: int) -> MonthCtx:
    # Local timezone-aware bounds for month
    tz = timezone.get_current_timezone()
    first_day = timezone.make_aware(datetime(year, month, 1, 0, 0, 0), tz)

    if month == 12:
        next_month = timezone.make_aware(datetime(year + 1, 1, 1, 0, 0, 0), tz)
    else:
        next_month = timezone.make_aware(datetime(year, month + 1, 1, 0, 0, 0), tz)

    return MonthCtx(
        year=year, month=month, first_day=first_day, last_day_exclusive=next_month
    )


def _parse_date_input(date_str: str):
    for fmt in ("%m-%d-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(date_str, fmt).date()
        except ValueError:
            continue
    raise ValueError("Invalid date")


def _date_only_default_dt(d) -> datetime:
    """
    Store datetime (future-proof), but effectively date-only today.
    Use 09:00 local to avoid DST/midnight edge cases.
    """
    tz = timezone.get_current_timezone()
    return timezone.make_aware(datetime(d.year, d.month, d.day, 9, 0, 0), tz)


@login_required
@require_http_methods(["GET"])
def month_view(
    request: HttpRequest, year: int | None = None, month: int | None = None
) -> HttpResponse:
    now = timezone.localtime()
    year = year or now.year
    month = month or now.month

    tz = timezone.get_current_timezone()
    first_day = timezone.make_aware(datetime(year, month, 1, 0, 0, 0), tz)
    if month == 12:
        next_month = timezone.make_aware(datetime(year + 1, 1, 1, 0, 0, 0), tz)
    else:
        next_month = timezone.make_aware(datetime(year, month + 1, 1, 0, 0, 0), tz)

    events = (
        CalendarEvent.objects.filter(start_dt__gte=first_day, start_dt__lt=next_month)
        .select_related("truckload")
        .order_by("start_dt", "id")
    )

    # Bucket events by display-date
    events_by_date = {}
    for ev in events:
        d = timezone.localtime(ev.start_dt).date()
        events_by_date.setdefault(d, []).append(ev)

    cal = calendar.Calendar(firstweekday=6)  # Sunday
    weeks = cal.monthdatescalendar(year, month)

    # Build a template-friendly structure (no dict indexing in template)
    grid = []
    for week in weeks:
        row = []
        for day in week:
            row.append(
                {
                    "date": day,
                    "in_month": (day.month == month),
                    "events": events_by_date.get(day, []),
                }
            )
        grid.append(row)

    return render(
        request,
        "schedule/month.html",
        {
            "year": year,
            "month": month,
            "month_name": calendar.month_name[month],
            "grid": grid,
        },
    )


@login_required
@require_http_methods(["GET"])
def agenda_view(request: HttpRequest) -> HttpResponse:
    # Next 30 days, grouped by date
    now = timezone.localtime()
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=30)

    events = (
        CalendarEvent.objects.filter(start_dt__gte=start, start_dt__lt=end)
        .select_related("truckload")
        .order_by("start_dt", "id")
    )

    grouped: dict = {}
    for ev in events:
        d = timezone.localtime(ev.start_dt).date()
        grouped.setdefault(d, []).append(ev)

    return render(
        request,
        "schedule/agenda.html",
        {
            "start": start.date(),
            "end": (end - timedelta(days=1)).date(),
            "grouped": grouped,
        },
    )


@login_required
@require_http_methods(["GET"])
def event_detail_fragment(request: HttpRequest, pk: int) -> HttpResponse:
    event = get_object_or_404(CalendarEvent.objects.select_related("truckload"), pk=pk)

    shed_count = None
    shed_serials = None

    if event.truckload_id:
        qs = event.truckload.shed_set.order_by("serial").values_list(
            "serial", flat=True
        )
        shed_serials = list(qs[:25])
        shed_count = event.truckload.shed_set.count()

    return render(
        request,
        "schedule/fragments/event_detail.html",
        {
            "event": event,
            "shed_count": shed_count,
            "shed_serials": shed_serials,
        },
    )


@login_required
@require_http_methods(["GET"])
def event_edit_fragment(request: HttpRequest, pk: int) -> HttpResponse:
    # Staff-gated fragment (don’t rely on hidden buttons)
    require_staff(request.user)

    ev = get_object_or_404(CalendarEvent.objects.select_related("truckload"), pk=pk)
    return render(request, "schedule/fragments/event_edit.html", {"event": ev})


@login_required
@require_http_methods(["POST"])
def event_update(request: HttpRequest, pk: int) -> HttpResponse:
    require_staff(request.user)

    ev = get_object_or_404(CalendarEvent, pk=pk)

    # Minimal “date-only” update: accept YYYY-MM-DD from form, store as dt @ 09:00 local
    date_str = request.POST.get("date", "").strip()
    if not date_str:
        return HttpResponse("Missing date", status=400)

    try:
        d = _parse_date_input(date_str)
    except ValueError:
        return HttpResponse("Invalid date", status=400)

    ev.start_dt = _date_only_default_dt(d)

    # Optional: if you keep end_dt, you can update similarly or leave unchanged
    ev.updated_by = request.user if hasattr(ev, "updated_by") else None
    ev.save()

    # Redirect back to month view (HTMX can handle swaps if you wire it)
    return redirect("schedule:month")


@login_required
@require_http_methods(["POST"])
def event_create(request: HttpRequest) -> HttpResponse:
    require_staff(request.user)

    # Expect: truckload_id, kind, date (YYYY-MM-DD), optional title/notes
    truckload_id = request.POST.get("truckload_id")
    kind = request.POST.get("kind", "").strip()
    date_str = request.POST.get("date", "").strip()

    if not truckload_id or not kind or not date_str:
        return HttpResponse("Missing required fields", status=400)

    try:
        d = _parse_date_input(date_str)
    except ValueError:
        return HttpResponse("Invalid date", status=400)

    start_dt = _date_only_default_dt(d)

    CalendarEvent.objects.create(
        truckload_id=truckload_id,
        kind=kind,
        start_dt=start_dt,
        all_day=True,
        title=(request.POST.get("title") or "").strip() or None,
        notes=(request.POST.get("notes") or "").strip(),
        created_by=request.user if hasattr(CalendarEvent, "created_by") else None,
        updated_by=request.user if hasattr(CalendarEvent, "updated_by") else None,
    )

    return redirect("schedule:month")

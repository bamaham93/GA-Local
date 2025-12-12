# schedule/services.py

from __future__ import annotations

from datetime import datetime

from django.utils import timezone

from inventory.models import TruckLoad
from .models import CalendarEvent


def _dt_for_date(d):
    """
    Store datetime (future-proof), but treat it as date-only for now.
    Use 09:00 local time to avoid midnight/DST edge cases.
    """
    tz = timezone.get_current_timezone()
    return timezone.make_aware(datetime(d.year, d.month, d.day, 9, 0, 0), tz)


def sync_events_for_truckload(load: TruckLoad) -> None:
    """
    Ensure CalendarEvents exist for the TruckLoad's key dates.
    - pickup_date -> LOAD_PICKUP
    - received_date -> LOAD_ARRIVAL

    If a date is removed, delete the corresponding event.
    """
    # Pickup event
    if load.pickup_date:
        CalendarEvent.objects.update_or_create(
            truckload=load,
            kind=CalendarEvent.Kind.LOAD_PICKUP,
            defaults={
                "title": f"Load {load.load_number} Pickup",
                "start_dt": _dt_for_date(load.pickup_date),
                "all_day": True,
                "status": CalendarEvent.Status.CONFIRMED,
            },
        )
    else:
        CalendarEvent.objects.filter(
            truckload=load,
            kind=CalendarEvent.Kind.LOAD_PICKUP,
        ).delete()

    # Arrival/received event
    if load.received_date:
        CalendarEvent.objects.update_or_create(
            truckload=load,
            kind=CalendarEvent.Kind.LOAD_ARRIVAL,
            defaults={
                "title": f"Load {load.load_number} Arrival",
                "start_dt": _dt_for_date(load.received_date),
                "all_day": True,
                "status": CalendarEvent.Status.CONFIRMED,
            },
        )
    else:
        CalendarEvent.objects.filter(
            truckload=load,
            kind=CalendarEvent.Kind.LOAD_ARRIVAL,
        ).delete()

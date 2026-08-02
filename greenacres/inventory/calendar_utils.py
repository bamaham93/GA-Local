"""Utility functions for generating calendar event links."""

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote_plus, urlencode


def following_monday(d: date) -> date:
    """Return the Monday of the week immediately following the week that contains *d*.

    The containing week is defined as the ISO week (Monday–Sunday) that holds *d*.
    The returned date is therefore always at least 1 day and at most 7 days after *d*.

    Examples::

        following_monday(date(2025, 9, 1))  # Monday  → 2025-09-08
        following_monday(date(2025, 9, 3))  # Wednesday → 2025-09-08
        following_monday(date(2025, 9, 7))  # Sunday   → 2025-09-08
        following_monday(date(2025, 9, 8))  # Monday   → 2025-09-15
    """
    # d.weekday() == 0 means Monday.  Subtract weekday to get Monday of current
    # week, then add 7 days to get the Monday of the *next* week.
    days_since_monday = d.weekday()  # 0=Mon … 6=Sun
    return d - timedelta(days=days_since_monday) + timedelta(weeks=1)


def assign_load_calendar_dates(loads) -> dict[int, date]:
    """
    Assign Marietta calendar dates to loads and return them by load id.

    Events are placed on the Monday following the load's pickup week. When
    multiple loads share the same pickup week, they are offset by sorted load
    order: first load on Monday, second on Tuesday, third on Wednesday, etc.
    """
    week_groups: dict[date, list] = defaultdict(list)
    for load in loads:
        if load.pickup_date:
            week_groups[following_monday(load.pickup_date)].append(load)

    dates_by_id = {}
    for monday, group in week_groups.items():
        group.sort(key=lambda load: (load.year, load.load_number))
        for offset, load in enumerate(group):
            calendar_date = monday + timedelta(days=offset)
            load._calendar_date = calendar_date
            if load.id is not None:
                dates_by_id[load.id] = calendar_date
    return dates_by_id


GOOGLE_CALENDAR_TEMPLATE_URL = "https://calendar.google.com/calendar/render"


def build_shed_calendar_details(
    shed,
    *,
    load=None,
    contained_in_serial: str | None = None,
) -> str:
    detail_lines = []
    if contained_in_serial:
        detail_lines.append(f"Contained inside of {contained_in_serial}")

    detail_lines.append(f"Customer: {shed.customer_code or 'N/A'}")

    if shed.door_location:
        detail_lines.append(f"Door: {shed.get_door_location_display()}")

    if load and load.notes:
        detail_lines.append(f"Load Notes: {load.notes}")
    if shed.notes:
        detail_lines.append(f"Shed Notes: {shed.notes}")

    return "\n".join(detail_lines)


def _format_google_datetime(d: date | datetime) -> str:
    """Format a date or datetime for Google Calendar API.

    Args:
        d: A date or datetime object

    Returns:
        Formatted string for Google Calendar (YYYYMMDD or YYYYMMDDTHHMMSSZ)

    Raises:
        ValueError: If datetime is not timezone-aware for non-all-day events
        TypeError: If input is not a date or datetime object
    """
    # Check for datetime first since datetime is a subclass of date
    if isinstance(d, datetime):
        if d.tzinfo is None:
            raise ValueError("Datetime must be timezone-aware for non-all-day events")
        utc = d.astimezone(timezone.utc)
        return utc.strftime("%Y%m%dT%H%M%SZ")
    elif isinstance(d, date):
        return d.strftime("%Y%m%d")
    else:
        raise TypeError("Input must be a date or datetime object")


def build_google_calendar_event_link(
    *,
    title: str,
    start: date | datetime,
    end: date | datetime,
    details: str | None = None,
    location: str | None = None,
    all_day: bool = False,
) -> str:
    """Build a Google Calendar event creation link.

    Args:
        title: Event title
        start: Start date or datetime
        end: End date or datetime
        details: Optional event description
        location: Optional event location
        all_day: Whether this is an all-day event (requires date objects)

    Returns:
        A Google Calendar URL that pre-fills the event form

    Raises:
        ValueError: If end is before start, or if end == start for non-all-day events
        TypeError: If date/datetime types don't match the all_day setting
    """
    if end < start:
        raise ValueError("End date/time must be after or equal to start date/time.")

    params = {
        "action": "TEMPLATE",
        "text": title,
    }

    if all_day:
        # For all-day events, we need pure date objects, not datetime
        if isinstance(start, datetime) or isinstance(end, datetime):
            raise TypeError("For all-day events, start and end must be date objects.")
        if not isinstance(start, date) or not isinstance(end, date):
            raise TypeError("For all-day events, start and end must be date objects.")
        # Google Calendar all-day events use YYYYMMDD/YYYYMMDD where the end date is exclusive.
        # So, if an event ends on 2026-02-11, the end parameter should be 2026-02-12.
        formatted_start = _format_google_datetime(start)
        # Add one day to the end date for Google Calendar's all-day event format
        formatted_end = _format_google_datetime(end + timedelta(days=1))
        params["dates"] = f"{formatted_start}/{formatted_end}"
    else:
        if not isinstance(start, datetime) or not isinstance(end, datetime):
            raise TypeError(
                "For non-all-day events, start and end must be datetime objects."
            )
        if end <= start:
            raise ValueError(
                "End datetime must be strictly after start datetime for non-all-day events."
            )
        params["dates"] = (
            f"{_format_google_datetime(start)}/{_format_google_datetime(end)}"
        )

    if details:
        params["details"] = details
    if location:
        params["location"] = location
    return f"{GOOGLE_CALENDAR_TEMPLATE_URL}?" + urlencode(params, quote_via=quote_plus)

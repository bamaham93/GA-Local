"""Date calculations and presentation data for the POS lead-time calculator."""

import calendar
import re
from dataclasses import dataclass
from datetime import date, timedelta


LEAD_TIME_PATTERN = re.compile(r"\s*(\d+)\s*(?:-\s*(\d+)\s*)?\Z")


@dataclass(frozen=True)
class LeadTimeRange:
    earliest: int
    latest: int


def parse_lead_time_range(value):
    """Parse a lead-time value such as ``6`` or ``6-7`` into numeric bounds."""
    match = LEAD_TIME_PATTERN.fullmatch(value or "")
    if not match:
        return None

    earliest = int(match.group(1))
    latest = int(match.group(2) or earliest)
    if earliest > latest:
        return None
    return LeadTimeRange(earliest=earliest, latest=latest)


def add_months(value, months):
    """Add calendar months while keeping the source day where the month permits it."""
    month_index = value.month - 1 + months
    year = value.year + month_index // 12
    month = month_index % 12 + 1
    return date(year, month, min(value.day, calendar.monthrange(year, month)[1]))


def add_interval(value, amount, unit):
    """Add a configured calendar interval to a date."""
    if unit == "days":
        return value + timedelta(days=amount)
    if unit == "weeks":
        return value + timedelta(weeks=amount)
    if unit == "months":
        return add_months(value, amount)
    raise ValueError("Unknown interval unit")


def next_scheduled_order_date(manufacturer, starting_date):
    """Return the first vendor order date on or after ``starting_date``."""
    schedule_values = [
        manufacturer.next_order_date is not None,
        manufacturer.order_interval_amount is not None,
        bool(manufacturer.order_interval_unit),
    ]
    if not any(schedule_values):
        return starting_date
    if not all(schedule_values):
        raise ValueError("Manufacturer order schedule needs configuration.")

    anchor = manufacturer.next_order_date
    amount = manufacturer.order_interval_amount
    unit = manufacturer.order_interval_unit
    if anchor >= starting_date:
        return anchor

    if unit == "days":
        interval_days = amount
        occurrences = ((starting_date - anchor).days + interval_days - 1) // interval_days
        return anchor + timedelta(days=occurrences * interval_days)
    if unit == "weeks":
        interval_days = amount * 7
        occurrences = ((starting_date - anchor).days + interval_days - 1) // interval_days
        return anchor + timedelta(days=occurrences * interval_days)

    # Calculate every candidate from the original anchor so a monthly schedule
    # anchored on the 31st returns to the 31st after shorter months.
    occurrences = 1
    candidate = add_months(anchor, amount)
    while candidate < starting_date:
        occurrences += 1
        candidate = add_months(anchor, occurrences * amount)
    return candidate


def add_lead_time(value, amount, unit):
    """Add one configured lead-time amount using calendar-day semantics."""
    if unit == "days":
        return value + timedelta(days=amount)
    if unit == "wks":
        return value + timedelta(weeks=amount)
    if unit == "months":
        return add_months(value, amount)
    raise ValueError("Unknown lead-time unit")


def calculate_lead_time_row(lead_time, starting_date):
    """Build one calculator row without allowing invalid configuration to mislead."""
    manufacturer = lead_time.manufacturer
    row = {
        "manufacturer": manufacturer,
        "lead_time": lead_time,
        "lead_time_label": (
            f"{lead_time.lead_time} {lead_time.get_leadtime_units_display()}"
        ),
        "shipping_days": manufacturer.shipping_days,
        "valid": False,
        "error": "",
    }

    lead_time_range = parse_lead_time_range(lead_time.lead_time)
    if not lead_time_range:
        row["error"] = "Lead time must be a number or range such as 6-7."
        return row

    try:
        order_date = next_scheduled_order_date(manufacturer, starting_date)
        earliest_arrival = add_lead_time(
            order_date, lead_time_range.earliest, lead_time.leadtime_units
        ) + timedelta(days=manufacturer.shipping_days)
        latest_arrival = add_lead_time(
            order_date, lead_time_range.latest, lead_time.leadtime_units
        ) + timedelta(days=manufacturer.shipping_days)
    except ValueError as exc:
        row["error"] = str(exc)
        return row

    row.update(
        {
            "valid": True,
            "order_date": order_date,
            "earliest_arrival": earliest_arrival,
            "latest_arrival": latest_arrival,
        }
    )
    return row


def add_timeline_positions(rows, starting_date):
    """Add percentage positions for timelines scaled to the longest valid result."""
    valid_rows = [row for row in rows if row["valid"]]
    if not valid_rows:
        return rows

    final_date = max(row["latest_arrival"] for row in valid_rows)
    total_days = max((final_date - starting_date).days, 1)
    for row in valid_rows:
        row["order_position"] = round(
            (row["order_date"] - starting_date).days / total_days * 100, 2
        )
        row["arrival_position"] = round(
            (row["earliest_arrival"] - starting_date).days / total_days * 100, 2
        )
        row["arrival_width"] = max(
            round(
                (row["latest_arrival"] - row["earliest_arrival"]).days
                / total_days
                * 100,
                2,
            ),
            1.0,
        )
        row["wait_width"] = row["order_position"]
        row["build_width"] = max(
            round(row["arrival_position"] - row["order_position"], 2), 0
        )
    return rows


def build_calendar_months(rows, starting_date):
    """Return month grids with Google Calendar-style order and ETA event bars."""
    valid_rows = [row for row in rows if row["valid"]]
    if not valid_rows:
        return []

    event_spans = []

    for row in valid_rows:
        label = f"{row['manufacturer'].name} — {row['lead_time'].product_line}"
        event_spans.extend(
            [
                {
                    "start": row["order_date"],
                    "end": row["order_date"],
                    "label": f"Order: {row['manufacturer'].name}",
                    "event_type": "order",
                },
                {
                    "start": row["earliest_arrival"],
                    "end": row["latest_arrival"],
                    "label": label,
                    "event_type": "arrival",
                },
            ]
        )

    final_date = max(row["latest_arrival"] for row in valid_rows)
    month_cursor = date(starting_date.year, starting_date.month, 1)
    final_month = date(final_date.year, final_date.month, 1)
    month_calendar = calendar.Calendar(firstweekday=6)
    months = []
    while month_cursor <= final_month:
        month_end = date(
            month_cursor.year,
            month_cursor.month,
            calendar.monthrange(month_cursor.year, month_cursor.month)[1],
        )
        weeks = []
        for week in month_calendar.monthdatescalendar(month_cursor.year, month_cursor.month):
            week_start, week_end = week[0], week[-1]
            week_events = []
            for event in event_spans:
                segment_start = max(event["start"], week_start, month_cursor)
                segment_end = min(event["end"], week_end, month_end)
                if segment_start > segment_end:
                    continue
                week_events.append(
                    {
                        **event,
                        "grid_start": segment_start.isoweekday() % 7 + 1,
                        "grid_end": segment_end.isoweekday() % 7 + 2,
                        "segment_start": segment_start,
                        "segment_end": segment_end,
                    }
                )

            # Assign non-overlapping event bars to lanes, as calendar apps do.
            lane_ends = []
            for event in sorted(
                week_events,
                key=lambda item: (item["grid_start"], item["grid_end"], item["label"]),
            ):
                for index, lane_end in enumerate(lane_ends):
                    if event["grid_start"] > lane_end:
                        event["lane"] = index + 1
                        lane_ends[index] = event["grid_end"] - 1
                        break
                else:
                    event["lane"] = len(lane_ends) + 1
                    lane_ends.append(event["grid_end"] - 1)

            weeks.append(
                {
                    "days": [
                    {
                        "date": day,
                        "in_month": day.month == month_cursor.month,
                    }
                    for day in week
                    ],
                    "events": week_events,
                }
            )
        months.append(
            {
                "label": month_cursor.strftime("%B %Y"),
                "weeks": weeks,
            }
        )
        month_cursor = add_months(month_cursor, 1)
    return months

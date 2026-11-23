"""Manager Time Card Review PDF parsing and punch-hour calculations."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal


ROW_RE = re.compile(r"(\d{1,2}/\d{1,2}/\d{4})\s+([A-Za-z]+)\s+(.*)$")
CODE_FIRST_RE = re.compile(r"^([A-Z0-9]{3,})\s+(.+)$")
CODE_LAST_RE = re.compile(r"^(.+?)([A-Z0-9]{5,})$")
TIME_RE = re.compile(r"\d{1,2}:\d{2}(?::\d{2})?(?:AM|PM|am|pm)?")
HOURS_RE = re.compile(r"^\d+(?:\.\d+)?$")
WEEKDAYS = {
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
}


@dataclass
class ParsedTimeCardEntry:
    employee_code: str
    employee_name: str
    work_date: date | None
    weekday: str
    start_1: str = ""
    end_1: str = ""
    start_2: str = ""
    end_2: str = ""
    reported_hours: Decimal | None = None


def normalize_time(value: str) -> str:
    value = value.strip().rstrip(":")
    match = re.match(
        r"^(\d{1,2})(?::(\d{1,2})(?::\d{1,2})?)?\s*([AaPp](?:\.?[Mm]\.?)?)?$", value
    )
    if not match:
        return value
    hour, minute, suffix = match.groups()
    result = f"{hour}:{minute or '00'}"
    if suffix:
        result += " " + ("AM" if suffix.lower().startswith("a") else "PM")
    return result


def parse_time(value: str) -> int | None:
    value = value.strip()
    if not value:
        return None
    normalized = normalize_time(value).upper()
    match = re.match(r"^(\d{1,2}):(\d{2})(?:\s*(AM|PM))?$", normalized)
    if not match:
        return None
    hour, minute, suffix = match.groups()
    hour, minute = int(hour), int(minute)
    if minute > 59:
        return None
    if suffix == "AM":
        if not 1 <= hour <= 12:
            return None
        hour = 0 if hour == 12 else hour
    elif suffix == "PM":
        if not 1 <= hour <= 12:
            return None
        hour = 12 if hour == 12 else hour + 12
    elif hour > 23:
        return None
    return hour * 60 + minute


def calculate_minutes(entry) -> int | None:
    total = 0
    complete_segment = False
    for start, end in ((entry.start_1, entry.end_1), (entry.start_2, entry.end_2)):
        if not start.strip() and not end.strip():
            continue
        start_minutes, end_minutes = parse_time(start), parse_time(end)
        if start_minutes is None or end_minutes is None:
            return None
        total += (
            end_minutes - start_minutes
            if end_minutes >= start_minutes
            else end_minutes + 1440 - start_minutes
        )
        complete_segment = True
    return total if complete_segment else None


def calculated_hours(entry) -> Decimal | None:
    minutes = calculate_minutes(entry)
    return (Decimal(minutes) / Decimal(60)) if minutes is not None else None


def flags_for(entry) -> list[str]:
    flags = []
    segments = (
        (entry.start_1.strip(), entry.end_1.strip()),
        (entry.start_2.strip(), entry.end_2.strip()),
    )
    for number, (start, end) in enumerate(segments, start=1):
        if start and not end:
            flags.append(f"Missing segment {number} end punch")
        if end and not start:
            flags.append(f"Missing segment {number} start punch")
    if not any(value for segment in segments for value in segment):
        flags.append("No punches found")
    for label, value in zip(
        ("Segment 1 start", "Segment 1 end", "Segment 2 start", "Segment 2 end"),
        (entry.start_1, entry.end_1, entry.start_2, entry.end_2),
    ):
        if value.strip() and parse_time(value) is None:
            flags.append(f"{label} is not a valid time")
    calculated = calculated_hours(entry)
    if entry.reported_hours is not None and calculated is not None:
        if abs(entry.reported_hours - calculated) >= Decimal("0.03"):
            flags.append(
                f"Reported {entry.reported_hours:.2f} differs from calculated {calculated:.2f}"
            )
        if calculated >= 12:
            flags.append(f"Long shift: {calculated:.2f} hours")
    return flags


def parse_time_card_text(text: str) -> list[ParsedTimeCardEntry]:
    entries = []
    employee_code = employee_name = ""
    expect_employee = False
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("Manager:"):
            expect_employee = True
            continue
        if expect_employee:
            match = CODE_FIRST_RE.match(line) or CODE_LAST_RE.match(line)
            if match:
                if CODE_FIRST_RE.match(line):
                    employee_code, employee_name = match.group(1), match.group(2)
                else:
                    employee_name, employee_code = match.group(1).strip(), match.group(
                        2
                    )
                expect_employee = False
            continue
        match = ROW_RE.search(line)
        if not match or match.group(2) not in WEEKDAYS:
            continue
        date_text, weekday, remainder = match.groups()
        try:
            work_date = datetime.strptime(date_text, "%m/%d/%Y").date()
        except ValueError:
            work_date = None
        tokens = remainder.split()
        reported = next(
            (Decimal(token) for token in tokens if HOURS_RE.match(token)), None
        )
        times = [normalize_time(match.group()) for match in TIME_RE.finditer(remainder)]
        entries.append(
            ParsedTimeCardEntry(
                employee_code,
                employee_name,
                work_date,
                weekday,
                *(times + ["", "", "", ""])[:4],
                reported,
            )
        )
    return entries

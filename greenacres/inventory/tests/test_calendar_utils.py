"""Tests for calendar_utils module."""

from datetime import date, datetime, timezone

from django.test import TestCase
from inventory.calendar_utils import (
    _format_google_datetime,
    assign_load_calendar_dates,
    build_google_calendar_event_link,
    following_monday,
)


class TestFollowingMonday(TestCase):
    """Tests for following_monday utility."""

    def test_from_monday_returns_next_monday(self):
        """A Monday input returns the Monday 7 days later."""
        # 2025-09-01 is a Monday
        self.assertEqual(following_monday(date(2025, 9, 1)), date(2025, 9, 8))

    def test_from_wednesday_returns_following_monday(self):
        """A Wednesday returns the Monday starting the next week."""
        # 2025-09-03 is a Wednesday; its week's Monday is Sep 1 → +7 = Sep 8
        self.assertEqual(following_monday(date(2025, 9, 3)), date(2025, 9, 8))

    def test_from_sunday_returns_next_monday(self):
        """A Sunday (last day of the ISO week) returns the very next day's Monday."""
        # 2025-09-07 is a Sunday; week Monday is Sep 1 → +7 = Sep 8
        self.assertEqual(following_monday(date(2025, 9, 7)), date(2025, 9, 8))

    def test_different_weeks_return_different_mondays(self):
        """Dates in different ISO weeks map to different following Mondays."""
        # Sep 7 (Sun, week of Sep 1) → Sep 8
        # Sep 8 (Mon, week of Sep 8) → Sep 15
        self.assertNotEqual(
            following_monday(date(2025, 9, 7)),
            following_monday(date(2025, 9, 8)),
        )

    def test_same_week_same_monday(self):
        """All dates within the same ISO week map to the same following Monday."""
        mon = following_monday(date(2025, 9, 1))
        tue = following_monday(date(2025, 9, 2))
        fri = following_monday(date(2025, 9, 5))
        sun = following_monday(date(2025, 9, 7))
        self.assertEqual(mon, tue)
        self.assertEqual(mon, fri)
        self.assertEqual(mon, sun)

    def test_year_boundary(self):
        """Works across a year boundary."""
        # 2025-12-29 is a Monday; following Monday = 2026-01-05
        self.assertEqual(following_monday(date(2025, 12, 29)), date(2026, 1, 5))


class TestAssignLoadCalendarDates(TestCase):
    """Tests for Marietta load calendar date assignment."""

    def test_same_pickup_week_offsets_by_load_order(self):
        class Load:
            def __init__(self, id, year, load_number, pickup_date):
                self.id = id
                self.year = year
                self.load_number = load_number
                self.pickup_date = pickup_date

        loads = [
            Load(3, 2025, 3, date(2025, 9, 3)),
            Load(1, 2025, 1, date(2025, 9, 1)),
            Load(2, 2025, 2, date(2025, 9, 2)),
        ]

        dates_by_id = assign_load_calendar_dates(loads)

        self.assertEqual(dates_by_id[1], date(2025, 9, 8))
        self.assertEqual(dates_by_id[2], date(2025, 9, 9))
        self.assertEqual(dates_by_id[3], date(2025, 9, 10))
        self.assertEqual(loads[1]._calendar_date, date(2025, 9, 8))


class TestFormatGoogleDatetime(TestCase):
    """Tests for _format_google_datetime function."""

    def test_format_date(self):
        """Test formatting a date object."""
        d = date(2026, 2, 11)
        result = _format_google_datetime(d)
        self.assertEqual(result, "20260211")

    def test_format_datetime_with_timezone(self):
        """Test formatting a timezone-aware datetime."""
        dt = datetime(2026, 2, 11, 14, 30, 0, tzinfo=timezone.utc)
        result = _format_google_datetime(dt)
        self.assertEqual(result, "20260211T143000Z")

    def test_format_datetime_without_timezone_raises_error(self):
        """Test that naive datetime raises ValueError."""
        dt = datetime(2026, 2, 11, 14, 30, 0)
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            _format_google_datetime(dt)

    def test_invalid_type_raises_error(self):
        """Test that invalid type raises TypeError."""
        with self.assertRaisesRegex(TypeError, "date or datetime"):
            _format_google_datetime("2026-02-11")


class TestBuildGoogleCalendarEventLink(TestCase):
    """Tests for build_google_calendar_event_link function."""

    def test_all_day_event_single_day(self):
        """Test creating an all-day event for a single day."""
        start_date = date(2026, 2, 11)
        end_date = date(2026, 2, 11)

        url = build_google_calendar_event_link(
            title="Test Event",
            start=start_date,
            end=end_date,
            all_day=True,
        )

        self.assertIn("action=TEMPLATE", url)
        self.assertIn("text=Test+Event", url)
        # End date should be one day after for Google Calendar format
        # The / is URL encoded as %2F
        self.assertIn("dates=20260211", url)
        self.assertIn("20260212", url)

    def test_all_day_event_with_details_and_location(self):
        """Test all-day event with additional details."""
        start_date = date(2026, 2, 11)
        end_date = date(2026, 2, 11)

        url = build_google_calendar_event_link(
            title="Shed Delivery - Load #2026-1",
            start=start_date,
            end=end_date,
            details="Customer: Smith\nDriver: Mike",
            location="475 Cobb Parkway N, Marietta GA 30062",
            all_day=True,
        )

        self.assertIn("action=TEMPLATE", url)
        self.assertIn("text=Shed+Delivery", url)
        self.assertIn("details=", url)
        self.assertIn("location=", url)
        self.assertIn("dates=20260211", url)
        self.assertIn("20260212", url)

    def test_multi_day_all_day_event(self):
        """Test all-day event spanning multiple days."""
        start_date = date(2026, 2, 11)
        end_date = date(2026, 2, 13)

        url = build_google_calendar_event_link(
            title="Multi-day Event",
            start=start_date,
            end=end_date,
            all_day=True,
        )

        # End date should be one day after the actual end date
        self.assertIn("dates=20260211", url)
        self.assertIn("20260214", url)

    def test_end_before_start_raises_error(self):
        """Test that end date before start date raises ValueError."""
        start_date = date(2026, 2, 13)
        end_date = date(2026, 2, 11)

        with self.assertRaisesRegex(ValueError, "after or equal"):
            build_google_calendar_event_link(
                title="Test",
                start=start_date,
                end=end_date,
                all_day=True,
            )

    def test_all_day_with_datetime_raises_error(self):
        """Test that using datetime for all-day event raises TypeError."""
        start_dt = datetime(2026, 2, 11, 9, 0, tzinfo=timezone.utc)
        end_dt = datetime(2026, 2, 11, 17, 0, tzinfo=timezone.utc)

        with self.assertRaisesRegex(TypeError, "date objects"):
            build_google_calendar_event_link(
                title="Test",
                start=start_dt,
                end=end_dt,
                all_day=True,
            )

    def test_non_all_day_with_date_raises_error(self):
        """Test that using date for non-all-day event raises TypeError."""
        start_date = date(2026, 2, 11)
        end_date = date(2026, 2, 11)

        with self.assertRaisesRegex(TypeError, "datetime objects"):
            build_google_calendar_event_link(
                title="Test",
                start=start_date,
                end=end_date,
                all_day=False,
            )

    def test_non_all_day_event(self):
        """Test creating a non-all-day event with specific times."""
        start_dt = datetime(2026, 2, 11, 9, 0, tzinfo=timezone.utc)
        end_dt = datetime(2026, 2, 11, 17, 0, tzinfo=timezone.utc)

        url = build_google_calendar_event_link(
            title="Meeting",
            start=start_dt,
            end=end_dt,
            all_day=False,
        )

        self.assertIn("action=TEMPLATE", url)
        self.assertIn("text=Meeting", url)
        self.assertIn("dates=20260211T090000Z", url)
        self.assertIn("20260211T170000Z", url)

    def test_non_all_day_same_time_raises_error(self):
        """Test that non-all-day event with same start and end raises ValueError."""
        start_dt = datetime(2026, 2, 11, 9, 0, tzinfo=timezone.utc)
        end_dt = datetime(2026, 2, 11, 9, 0, tzinfo=timezone.utc)

        with self.assertRaisesRegex(ValueError, "strictly after"):
            build_google_calendar_event_link(
                title="Test",
                start=start_dt,
                end=end_dt,
                all_day=False,
            )

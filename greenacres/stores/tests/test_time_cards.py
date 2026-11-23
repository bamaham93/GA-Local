from datetime import date
from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse

from stores.models import TimeCardBatch, TimeCardEmployee, TimeCardEntry
from stores.timecards import calculated_hours, flags_for, parse_time_card_text


class TimeCardParsingTest(TestCase):
    def test_parses_manager_report_and_calculates_hours(self):
        entries = parse_time_card_text(
            """Manager: Example Manager
EMP001 Example Employee
8/24/2026 Monday 9:47:00AM USER 5:01:00PM USER 7.23
8/28/2026 Friday 9:21:00AM USER 0.00"""
        )
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0].employee_name, "Example Employee")
        self.assertEqual(entries[0].start_1, "9:47 AM")
        self.assertEqual(entries[0].end_1, "5:01 PM")
        self.assertEqual(entries[1].reported_hours, Decimal("0.00"))

    def test_flags_missing_punch_and_handles_overnight_shift(self):
        batch = TimeCardBatch.objects.create()
        entry = TimeCardEntry.objects.create(batch=batch, start_1="10 PM", end_1="2 AM")
        self.assertEqual(calculated_hours(entry), Decimal("4"))
        entry.end_1 = ""
        self.assertEqual(flags_for(entry), ["Missing segment 1 end punch"])


class TimeCardHoursViewTest(TestCase):
    def setUp(self):
        management, _ = Group.objects.get_or_create(name="Management")
        self.manager = User.objects.create_user(username="manager", password="pw")
        self.manager.groups.add(management)
        self.regular = User.objects.create_user(username="regular", password="pw")

    def test_management_user_can_open_page_and_save_entry(self):
        self.client.force_login(self.manager)
        batch = TimeCardBatch.objects.create(created_by=self.manager)
        entry = TimeCardEntry.objects.create(batch=batch, employee_name="Casey")
        url = reverse("management:time_card_hours")
        response = self.client.get(url, {"batch": batch.pk})
        self.assertContains(response, "Time Card Hours")
        response = self.client.post(
            url,
            {
                "action": "save_entries",
                "batch_id": batch.pk,
                f"entry_{entry.pk}_employee_name": "Casey",
                f"entry_{entry.pk}_work_date": "2026-08-24",
                f"entry_{entry.pk}_start_1": "8 AM",
                f"entry_{entry.pk}_end_1": "5 PM",
                f"entry_{entry.pk}_start_2": "",
                f"entry_{entry.pk}_end_2": "",
                f"entry_{entry.pk}_reviewed": "on",
            },
        )
        self.assertEqual(response.status_code, 200)
        entry.refresh_from_db()
        self.assertEqual(entry.work_date, date(2026, 8, 24))
        self.assertEqual(entry.weekday, "Monday")
        self.assertTrue(entry.reviewed)

    def test_non_management_user_is_forbidden(self):
        self.client.force_login(self.regular)
        self.assertEqual(
            self.client.get(reverse("management:time_card_hours")).status_code, 403
        )

    def test_active_employee_without_time_is_flagged(self):
        self.client.force_login(self.manager)
        batch = TimeCardBatch.objects.create(created_by=self.manager)
        jerry = TimeCardEmployee.objects.create(name="Jerry Walker")
        working_employee = TimeCardEmployee.objects.create(name="Casey Working")
        TimeCardEntry.objects.create(
            batch=batch,
            employee=working_employee,
            employee_name="Casey Working",
        )

        response = self.client.get(
            reverse("management:time_card_hours"), {"batch": batch.pk}
        )

        self.assertContains(response, "No time this week")
        self.assertContains(response, jerry.name)
        self.assertEqual(list(response.context["missing_roster_employees"]), [jerry])

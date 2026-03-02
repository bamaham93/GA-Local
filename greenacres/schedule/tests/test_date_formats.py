from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from inventory.models import TruckLoad
from schedule.models import CalendarEvent


class ScheduleUsDateFormatTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.staff = user_model.objects.create_user(
            username="staff", password="pw", is_staff=True
        )
        self.client.force_login(self.staff)
        self.load = TruckLoad.objects.create(year=2025, load_number=300)

    def test_event_create_accepts_mm_dd_yyyy(self):
        resp = self.client.post(
            reverse("schedule:event_create"),
            {
                "truckload_id": self.load.id,
                "kind": CalendarEvent.Kind.OTHER,
                "date": "07-04-2025",
            },
        )
        self.assertRedirects(resp, reverse("schedule:month"))
        event = CalendarEvent.objects.get(truckload=self.load, kind=CalendarEvent.Kind.OTHER)
        self.assertEqual(event.display_date, date(2025, 7, 4))

    def test_event_update_accepts_mm_dd_yyyy(self):
        event = CalendarEvent.objects.create(
            truckload=self.load,
            kind=CalendarEvent.Kind.LOAD_PICKUP,
            start_dt=CalendarEvent.default_dt_for_date(date(2025, 7, 1)),
        )

        resp = self.client.post(
            reverse("schedule:event_update", args=[event.id]),
            {"date": "07-08-2025"},
        )
        self.assertRedirects(resp, reverse("schedule:month"))

        event.refresh_from_db()
        self.assertEqual(event.display_date, date(2025, 7, 8))

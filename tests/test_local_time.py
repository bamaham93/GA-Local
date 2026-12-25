"""People see their own local time. The server and database stay on UTC."""

import re
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch

from delivery.services.load_ordering import mark_load_ordered
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import connection
from django.http import HttpResponse
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone as django_timezone
from greenacres.middleware import TIME_ZONE_COOKIE, LocalTimeMiddleware
from inventory.models import OrderNote, Shed, TruckLoad
from inventory.services.order_readiness import shed_readiness

# 9:30 PM on New Year's Eve in Georgia, already 2027 in UTC.
NEW_YEARS_EVE = datetime(2027, 1, 1, 2, 30, tzinfo=timezone.utc)


def at(moment):
    return patch("django.utils.timezone.now", return_value=moment)


class LocalTimeTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("planner", is_staff=True)
        self.client.force_login(self.user)
        self.load = TruckLoad.objects.create(year=2026, load_number=5)

    def zone(self, name):
        self.client.cookies[TIME_ZONE_COOKIE] = name

    def order(self):
        with at(NEW_YEARS_EVE):
            self.client.post(reverse("mark_load_ordered", args=[self.load.pk]))
        self.load.refresh_from_db()
        return self.load.order_date

    def test_marking_ordered_in_the_evening_uses_the_local_date(self):
        self.zone("America%2FNew_York")
        self.assertEqual(self.order(), date(2026, 12, 31))

    def test_each_person_gets_their_own_zone_and_utc_without_one(self):
        seen = []

        def view(request):
            now = datetime(2026, 7, 1, 12, 0, tzinfo=timezone.utc)
            seen.append(django_timezone.localtime(now).hour)
            return HttpResponse()

        middleware = LocalTimeMiddleware(view)
        for name in (
            "America%2FNew_York",
            "America/Los_Angeles",
            "",
            "Not/AZone",
            "../../etc/passwd",
            "x" * 5000,
        ):
            request = RequestFactory().get("/")
            request.COOKIES[TIME_ZONE_COOKIE] = name
            middleware(request)
        self.assertEqual(seen, [8, 5, 12, 12, 12, 12])
        self.assertEqual(django_timezone.get_current_timezone_name(), "UTC")

    def test_the_zone_is_dropped_after_an_error(self):
        def view(request):
            raise ValueError

        request = RequestFactory().get("/")
        request.COOKIES[TIME_ZONE_COOKIE] = "America/New_York"
        with self.assertRaises(ValueError):
            LocalTimeMiddleware(view)(request)
        self.assertEqual(django_timezone.get_current_timezone_name(), "UTC")

    def test_the_server_and_database_stay_on_utc(self):
        self.assertEqual(settings.TIME_ZONE, "UTC")
        shed = Shed.objects.create(
            serial="TZ1", width="8", length="8", style="AFram", status="toord"
        )
        with django_timezone.override("America/New_York"), at(NEW_YEARS_EVE):
            note = OrderNote.objects.create(shed=shed, check_key="x", note="n")
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT created_at FROM inventory_ordernote WHERE id = %s", [note.pk]
            )
            self.assertIn("2027-01-01 02:30", str(cursor.fetchone()[0]))

    def test_new_serials_use_the_local_year(self):
        with django_timezone.override("America/New_York"), at(NEW_YEARS_EVE):
            self.assertTrue(Shed.generate_next_serial().startswith("LS26"))
            self.assertEqual(
                mark_load_ordered(self.load).order_date, date(2026, 12, 31)
            )

    def test_a_note_holds_for_people_in_other_zones(self):
        shed = Shed.objects.create(
            serial="TZ2", width="8", length="8", style="AFram", status="toord"
        )
        shed.own_sheets.create(
            kind="extra", pdf=b"x", pages=1, fingerprint="old", uploaded_by=self.user
        )
        shed.own_sheets.update(uploaded_at=NEW_YEARS_EVE)

        def check(zone):
            with django_timezone.override(zone):
                checks = shed_readiness(Shed.objects.get(pk=shed.pk)).checks
            return next(c for c in checks if c.key == "buildsheet")

        east = check("America/New_York")
        self.assertIn("Dec 31, 2026", east.detail)
        self.assertIn("Jan 01, 2027", check("UTC").detail)
        OrderNote.objects.create(
            shed=shed,
            check_key=east.key,
            problem=east.detail,
            context=east.context,
            reason="correct",
            note="Fine",
        )
        self.assertFalse(check("UTC").open)

    def test_pages_ask_for_the_zone(self):
        page = self.client.get(reverse("order_readiness"))
        self.assertContains(page, "cc_timezone")
        self.assertContains(page, 'data-reload="yes"')


def test_code_does_not_work_out_today_from_the_server_clock():
    """date.today() and friends give the UTC date, which is tomorrow by evening."""
    wrong = re.compile(
        r"\bdate\.today\(\)|datetime\.(now|today)\(\)|utcnow\(|now\(\)\.date\(\)"
    )
    # Run by the scheduler, with nobody's zone to use.
    allowed = {"send_listings_report.py"}
    root = Path(settings.BASE_DIR)
    found = [
        f"{path.relative_to(root)}:{number}"
        for path in root.rglob("*.py")
        if not {"migrations", "tests"} & set(path.parts)
        and not path.name.startswith("test")
        and path.name not in allowed
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if wrong.search(line)
    ]
    assert found == []

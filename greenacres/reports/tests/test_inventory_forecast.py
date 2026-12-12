# file: reports/tests/test_inventory_forecast.py
"""Tests for the supply-only stock shed Inventory Forecast (issue 640)."""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from inventory.models import POShippingShedLink, Shed, ShedShipmentPart, TruckLoad
from reports.querying.inventory_forecast import (
    ARRIVAL_OVERDUE,
    ARRIVAL_RECEIVED,
    ARRIVAL_SCHEDULED,
    build_inventory_forecast,
    build_step_chart,
)
from stores.models import Store

pytestmark = pytest.mark.fast

TODAY = date(2026, 6, 1)
_load_numbers = iter(range(1, 10_000))


def _shed(**kwargs):
    defaults = dict(
        serial="",
        width="10",
        length="12",
        style="M",
        siding_painted=True,
        siding_color="Whi",
        trim_color="Black",
        roofing_color="DBla",
        status=Shed.Status.INVENTORY,
    )
    defaults.update(kwargs)
    return Shed.objects.create(**defaults)


def _ordered(**kwargs):
    kwargs.setdefault("status", Shed.Status.ORDERED)
    kwargs.setdefault("customer_code", "GAGA")
    return _shed(**kwargs)


def _load(**kwargs):
    kwargs.setdefault("year", 2026)
    kwargs.setdefault("load_number", next(_load_numbers))
    return TruckLoad.objects.create(**kwargs)


def _forecast(store=None, **kwargs):
    kwargs.setdefault("today", TODAY)
    kwargs.setdefault("end", TODAY + timedelta(days=90))
    kwargs.setdefault("transit_days", 0)
    return build_inventory_forecast(store, **kwargs)


def _value_on(forecast, day):
    return dict(forecast.series)[day]


class OnHandTests(TestCase):
    def setUp(self):
        Store.objects.update(active=False)
        self.store = Store.objects.create(
            name="Forecast Store A", code="fc-a", stock_shed_target=40
        )
        self.other = Store.objects.create(
            name="Forecast Store B", code="fc-b", stock_shed_target=10
        )

    def test_counts_blank_and_gaga_inventory_and_reports_customer_held(self):
        _shed(store=self.store)
        _shed(store=self.store, customer_code="GAGA")
        _shed(store=self.store, customer_code="SMITH")
        _shed(store=self.store, status=Shed.Status.SOLD)
        _shed(store=self.other)

        forecast = _forecast(self.store)

        self.assertEqual(forecast.on_hand, 2)
        self.assertEqual(forecast.customer_held_count, 1)
        self.assertEqual(forecast.series[0], (TODAY, 2))
        self.assertEqual(forecast.target, 40)

    def test_all_stores_sums_active_targets(self):
        _shed(store=self.store)
        _shed(store=self.other)
        forecast = _forecast(None)
        self.assertEqual(forecast.on_hand, 2)
        self.assertEqual(forecast.target, 50)


class IncomingTests(TestCase):
    def test_ordered_gaga_shed_steps_up_on_pickup_and_customer_order_is_ignored(self):
        _shed()
        pickup = TODAY + timedelta(days=7)
        load = _load(pickup_date=pickup)
        _ordered(load=load)
        _ordered(load=load, customer_code="JONES")

        forecast = _forecast()

        self.assertEqual(_value_on(forecast, pickup - timedelta(days=1)), 1)
        self.assertEqual(_value_on(forecast, pickup), 2)
        self.assertEqual(forecast.end_total, 2)
        self.assertEqual(len(forecast.arrivals), 1)
        arrival = forecast.arrivals[0]
        self.assertEqual(arrival.load, load)
        self.assertEqual(arrival.status, ARRIVAL_SCHEDULED)
        self.assertEqual(arrival.count, 1)
        self.assertEqual(arrival.running_total, 2)

    def test_transit_days_shift_the_arrival(self):
        pickup = TODAY + timedelta(days=5)
        _ordered(load=_load(pickup_date=pickup))
        forecast = _forecast(transit_days=3)
        self.assertEqual(forecast.arrivals[0].expected_date, pickup + timedelta(days=3))

    @override_settings(INVENTORY_FORECAST_TRANSIT_DAYS="2")
    def test_transit_days_default_comes_from_settings(self):
        pickup = TODAY + timedelta(days=5)
        _ordered(load=_load(pickup_date=pickup))
        forecast = build_inventory_forecast(None, today=TODAY)
        self.assertEqual(forecast.transit_days, 2)
        self.assertEqual(forecast.arrivals[0].expected_date, pickup + timedelta(days=2))

    def test_received_date_wins_over_pickup_date(self):
        pickup = TODAY + timedelta(days=3)
        received = TODAY + timedelta(days=10)
        _ordered(load=_load(pickup_date=pickup, received_date=received))
        forecast = _forecast(transit_days=1)
        arrival = forecast.arrivals[0]
        self.assertEqual(arrival.expected_date, received)
        self.assertEqual(arrival.status, ARRIVAL_RECEIVED)
        self.assertEqual(len(forecast.received_still_ordered), 1)

    def test_kit_inside_a_container_uses_the_containers_load(self):
        pickup = TODAY + timedelta(days=4)
        load = _load(pickup_date=pickup)
        container = _ordered(load=load, customer_code="BROWN")
        _ordered(contained_in_shed=container)
        forecast = _forecast()
        self.assertEqual(forecast.arrivals[0].load, load)
        self.assertEqual(forecast.arrivals[0].count, 1)

    def test_split_shed_counts_once_on_its_latest_part(self):
        early = _load(pickup_date=TODAY + timedelta(days=5))
        late = _load(pickup_date=TODAY + timedelta(days=20))
        shed = _ordered()
        ShedShipmentPart.objects.create(
            shed=shed, part_name="A", width="10", length="6", load=early
        )
        ShedShipmentPart.objects.create(
            shed=shed, part_name="B", width="10", length="6", load=late
        )

        forecast = _forecast()

        self.assertEqual(forecast.arriving_in_window, 1)
        self.assertEqual(forecast.arrivals[0].load, late)
        self.assertEqual(_value_on(forecast, TODAY + timedelta(days=19)), 0)
        self.assertEqual(_value_on(forecast, TODAY + timedelta(days=20)), 1)

    def test_split_shed_with_an_unassigned_part_is_unscheduled(self):
        load = _load(pickup_date=TODAY + timedelta(days=5))
        shed = _ordered()
        ShedShipmentPart.objects.create(
            shed=shed, part_name="A", width="10", length="6", load=load
        )
        ShedShipmentPart.objects.create(
            shed=shed, part_name="B", width="10", length="6"
        )

        forecast = _forecast()

        self.assertEqual(forecast.arrivals, [])
        self.assertEqual([u.shed for u in forecast.unscheduled], [shed])
        self.assertEqual(forecast.unscheduled[0].reason, "B is not on a load yet")

    def test_past_unreceived_pickup_counts_today_and_is_overdue(self):
        planned = TODAY - timedelta(days=3)
        _ordered(load=_load(pickup_date=planned))
        forecast = _forecast()
        arrival = forecast.arrivals[0]
        self.assertEqual(arrival.expected_date, TODAY)
        self.assertEqual(arrival.planned_date, planned)
        self.assertEqual(arrival.status, ARRIVAL_OVERDUE)
        self.assertEqual(forecast.series[0], (TODAY, 1))

    def test_date_fallbacks_then_unscheduled(self):
        undated = _load()
        shed_pickup = TODAY + timedelta(days=6)
        po_date = TODAY + timedelta(days=12)
        _ordered(load=undated, pickup_date=shed_pickup)
        via_po = _ordered(load=undated)
        POShippingShedLink.objects.create(
            shed=via_po,
            po_number="PO-S",
            normalized_po_number="POS",
            shipping_date=po_date,
        )
        _ordered(load=undated)
        _ordered()

        forecast = _forecast()

        dates = sorted(a.expected_date for a in forecast.arrivals)
        self.assertEqual(dates, [shed_pickup, po_date])
        reasons = sorted(item.reason for item in forecast.unscheduled)
        self.assertEqual(
            reasons, [f"Load {undated.load_number} has no pickup date", "Not on a load"]
        )

    def test_po_with_received_quantity_is_excluded_and_listed(self):
        load = _load(pickup_date=TODAY + timedelta(days=2))
        shed = _ordered(load=load)
        POShippingShedLink.objects.create(
            shed=shed,
            po_number="PO-R",
            normalized_po_number="POR",
            received_quantity=Decimal("1"),
        )
        forecast = _forecast()
        self.assertEqual(forecast.arrivals, [])
        self.assertEqual(forecast.received_on_po, [shed])

    def test_to_order_toggle_is_off_by_default(self):
        load = _load(pickup_date=TODAY + timedelta(days=2))
        _shed(status=Shed.Status.TO_ORDER, customer_code="GAGA", load=load)
        _shed(status=Shed.Status.TO_ORDER, customer_code="GAGA")  # not on a load

        self.assertEqual(_forecast().arriving_in_window, 0)
        on = _forecast(include_to_order=True)
        self.assertEqual(on.arriving_in_window, 1)
        self.assertEqual(on.unscheduled, [])


class FilterTests(TestCase):
    def test_width_and_garage_filters(self):
        load = _load(pickup_date=TODAY + timedelta(days=2))
        _ordered(load=load, width="10")
        _ordered(load=load, width="12")
        _ordered(load=load, width="12", style=Shed.Style.A_FRAME_GARAGE)
        _shed(width="12", style=Shed.Style.CLASSIC_GARAGE)

        self.assertEqual(_forecast(width="12").end_total, 3)
        garages = _forecast(style="garages")
        self.assertEqual(garages.on_hand, 1)
        self.assertEqual(garages.end_total, 2)

    def test_window_excludes_later_load(self):
        _ordered(load=_load(pickup_date=TODAY + timedelta(days=10)))
        later = _load(pickup_date=TODAY + timedelta(days=45))
        _ordered(load=later)

        forecast = _forecast(end=TODAY + timedelta(days=30))

        self.assertEqual(forecast.end_total, 1)
        self.assertEqual(len(forecast.series), 31)
        self.assertEqual(forecast.later_arrivals[0].load, later)

    def test_by_width_breakdown_and_chart(self):
        _shed(width="10")
        _ordered(load=_load(pickup_date=TODAY + timedelta(days=3)), width="12")
        forecast = _forecast(end=TODAY + timedelta(days=30))
        self.assertEqual(forecast.end_by_width, {"10": 1, "12": 1})
        chart = build_step_chart(forecast, by_width=True)
        self.assertEqual([b["width"] for b in chart["bands"]], ["10", "12"])
        self.assertEqual(len(chart["steps"]), 1)
        self.assertTrue(chart["line_path"].startswith("M"))


class ViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("forecast_user", password="pass")

    def test_login_required(self):
        response = self.client.get(reverse("inventory_forecast"))
        self.assertEqual(response.status_code, 302)

    def test_renders_with_no_loads_and_bad_filters_fall_back(self):
        self.client.force_login(self.user)
        response = self.client.get(
            reverse("inventory_forecast"),
            {
                "end": "not-a-date",
                "days": "abc",
                "width": "99",
                "style": "nope",
                "store": "x",
            },
        )
        self.assertEqual(response.status_code, 200)
        params = response.context["params"]
        self.assertEqual(params["days"], 90)
        self.assertEqual(params["width"], "")
        self.assertEqual(params["style"], "")
        self.assertContains(response, "No stock sheds are scheduled to arrive")

    def test_renders_a_load_row(self):
        self.client.force_login(self.user)
        load = _load(pickup_date=date.today() + timedelta(days=5))
        _ordered(load=load, serial="LS26FC1")
        response = self.client.get(
            reverse("inventory_forecast"),
            {"days": "30", "group": "width", "to_order": "1"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f"Load {load.load_number}")
        self.assertContains(response, "LS26FC1")
        self.assertTrue(response.context["params"]["include_to_order"])

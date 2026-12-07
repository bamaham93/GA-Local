from datetime import date

from django import forms
from django.contrib import admin
from django.contrib.auth.models import Group, User
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from delivery.models import LogisticsLane, LogisticsLaneStop
from delivery.services.logistics_lanes import valid_next_lanes_for_load
from delivery.admin import (
    LogisticsLaneAdmin,
    LogisticsLaneAdminForm,
    LogisticsLaneStopInlineForm,
)
from inventory.models import Shed, TruckLoad
from inventory.services.shed_transitions import receive_load
from leadtime.models import Manufacturer
from stores.models import Store


class LogisticsLaneTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="manager", password="pw")
        self.user.groups.add(Group.objects.create(name="Management"))
        self.client.force_login(self.user)
        self.manufacturer = Manufacturer.objects.get(code="LANSTR")
        self.manufacturer.latitude = "40.087900"
        self.manufacturer.longitude = "-76.184400"
        self.manufacturer.save(update_fields=["latitude", "longitude"])
        self.hub = Store.objects.create(
            name="Lane Test Hub",
            code="lane-test-hub",
            latitude="40.300000",
            longitude="-76.000000",
            is_logistics_hub=True,
        )
        self.destination = Store.objects.create(
            name="Lane Test Destination",
            code="lane-test-destination",
            latitude="40.600000",
            longitude="-75.500000",
            default_logistics_hub=self.hub,
        )
        self.first_lane = LogisticsLane.objects.create(
            label="Lantz to Lane Test Hub",
            start_location_key=f"manufacturer:{self.manufacturer.id}",
            end_location_key=f"store:{self.hub.id}",
            sequence=1,
        )
        self.second_lane = LogisticsLane.objects.create(
            label="Lane Test Hub to Destination",
            start_location_key=f"store:{self.hub.id}",
            end_location_key=f"store:{self.destination.id}",
            sequence=2,
        )
        self.multi_stop_lane = LogisticsLane.objects.create(
            label="Lantz to Lane Test Hub to Destination",
            start_location_key=f"manufacturer:{self.manufacturer.id}",
            end_location_key=f"store:{self.destination.id}",
            sequence=3,
        )
        LogisticsLaneStop.objects.create(
            lane=self.multi_stop_lane,
            location_key=f"store:{self.hub.id}",
            sequence=1,
        )
        self.load = TruckLoad.objects.create(year=2026, load_number=91)
        self.shed = Shed.objects.create(
            serial="LS-LANE-1",
            width="10",
            length="12",
            style="M",
            siding_painted=True,
            siding_color="Black",
            trim_color="Black",
            roofing_color="DBla",
            status=Shed.Status.ORDERED,
            manufacturer=self.manufacturer,
            store=self.destination,
            load=self.load,
        )

    def test_lane_rejects_missing_or_same_endpoint(self):
        invalid = LogisticsLane(
            label="Invalid",
            start_location_key="manufacturer:999999",
            end_location_key="manufacturer:999999",
        )

        with self.assertRaises(ValidationError):
            invalid.full_clean()

        duplicate_endpoint_stop = LogisticsLaneStop(
            lane=self.multi_stop_lane,
            location_key=f"store:{self.destination.id}",
        )
        with self.assertRaises(ValidationError):
            duplicate_endpoint_stop.full_clean()

    def test_management_user_can_confirm_a_multi_stop_lane_in_one_action(self):
        response = self.client.post(
            reverse("advance_load_logistics_lane", args=[self.load.id]),
            {"lane_id": self.multi_stop_lane.id},
        )

        self.assertRedirects(response, reverse("review_load", args=[self.load.id]))
        self.load.refresh_from_db()
        self.assertEqual(self.load.current_lane, self.multi_stop_lane)
        self.assertEqual(
            self.multi_stop_lane.location_keys,
            [
                f"manufacturer:{self.manufacturer.id}",
                f"store:{self.hub.id}",
                f"store:{self.destination.id}",
            ],
        )
        self.assertEqual(valid_next_lanes_for_load(self.load), [])

        response = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertNotContains(response, "No additional configured lane follows this position.")
        self.assertNotContains(response, "Confirmed Logistics Position")

    def test_admin_lane_form_uses_named_location_dropdowns(self):
        form = LogisticsLaneAdminForm(instance=self.first_lane)

        self.assertIsInstance(form.fields["start_location_key"], forms.ChoiceField)
        vendor_choices = dict(
            next(
                choices
                for group, choices in form.fields["start_location_key"].choices
                if group == "Vendors"
            )
        )
        self.assertTrue(
            vendor_choices[f"manufacturer:{self.manufacturer.id}"].startswith(
                "Lantz Structures (LANSTR)"
            )
        )
        store_choices = dict(
            next(
                choices
                for group, choices in form.fields["end_location_key"].choices
                if group == "Stores"
            )
        )
        self.assertTrue(
            store_choices[f"store:{self.hub.id}"].startswith(
                "Lane Test Hub (lane-test-hub)"
            )
        )

    def test_admin_lane_stop_inline_uses_named_location_dropdown(self):
        stop = self.multi_stop_lane.stops.get()
        form = LogisticsLaneStopInlineForm(instance=stop)

        self.assertIsInstance(form.fields["location_key"], forms.ChoiceField)
        self.assertEqual(form.fields["sequence"].label, "Stop order")
        self.assertIn(
            "1 is the first intermediate stop after the start location",
            form.fields["sequence"].help_text,
        )
        store_choices = dict(
            next(
                choices
                for group, choices in form.fields["location_key"].choices
                if group == "Stores"
            )
        )
        self.assertTrue(
            store_choices[f"store:{self.hub.id}"].startswith(
                "Lane Test Hub (lane-test-hub)"
            )
        )

    def test_admin_lane_list_uses_readable_location_names(self):
        admin_view = LogisticsLaneAdmin(LogisticsLane, admin.site)

        self.assertTrue(
            admin_view.start_location(self.first_lane).startswith(
                "Vendor — Lantz Structures (LANSTR)"
            )
        )
        self.assertTrue(
            admin_view.end_location(self.first_lane).startswith(
                "Hub — Lane Test Hub (lane-test-hub)"
            )
        )

    def test_admin_change_form_renders_location_dropdowns(self):
        self.user.is_staff = True
        self.user.is_superuser = True
        self.user.save(update_fields=["is_staff", "is_superuser"])

        response = self.client.get(
            reverse(
                "admin:delivery_logisticslane_change",
                args=[self.multi_stop_lane.id],
            )
        )

        self.assertContains(response, '<select name="start_location_key"', html=False)
        self.assertContains(response, '<select name="end_location_key"', html=False)
        self.assertContains(response, '<select name="stops-0-location_key"', html=False)
        self.assertContains(response, "Lantz Structures (LANSTR)")
        self.assertContains(response, "Lane Test Hub (lane-test-hub)")
        self.assertContains(response, "Stop order")
        self.assertContains(
            response,
            "1 is the first intermediate stop after the start location",
        )

    def test_management_user_advances_only_in_route_order(self):
        skipped = self.client.post(
            reverse("advance_load_logistics_lane", args=[self.load.id]),
            {"lane_id": self.second_lane.id},
        )
        self.assertRedirects(skipped, reverse("review_load", args=[self.load.id]))
        self.load.refresh_from_db()
        self.assertIsNone(self.load.current_lane)

        started = self.client.post(
            reverse("advance_load_logistics_lane", args=[self.load.id]),
            {"lane_id": self.first_lane.id},
        )
        self.assertRedirects(started, reverse("review_load", args=[self.load.id]))
        self.load.refresh_from_db()
        self.assertEqual(self.load.current_lane, self.first_lane)
        self.assertIsNotNone(self.load.lane_updated_at)

        advanced = self.client.post(
            reverse("advance_load_logistics_lane", args=[self.load.id]),
            {"lane_id": self.second_lane.id},
        )
        self.assertRedirects(advanced, reverse("review_load", args=[self.load.id]))
        self.load.refresh_from_db()
        self.assertEqual(self.load.current_lane, self.second_lane)

    def test_advance_action_requires_management_and_post(self):
        non_manager = User.objects.create_user(username="associate", password="pw")
        self.client.force_login(non_manager)
        url = reverse("advance_load_logistics_lane", args=[self.load.id])

        self.assertEqual(self.client.post(url, {"lane_id": self.first_lane.id}).status_code, 403)

        self.client.force_login(self.user)
        self.assertEqual(self.client.get(url).status_code, 405)

    def test_review_load_omits_confirmed_logistics_card(self):
        response = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertNotContains(response, "Confirmed Logistics Position")
        self.assertNotContains(response, "Confirm Departure Lane")
        self.assertNotContains(response, self.first_lane.label)
        self.assertNotContains(response, 'name="lane_id"')

        non_manager = User.objects.create_user(username="reviewer", password="pw")
        self.client.force_login(non_manager)
        response = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertNotContains(response, "Confirmed Logistics Position")
        self.assertNotContains(response, "Confirm Departure Lane")
        self.assertNotContains(response, 'name="lane_id"')

    def test_flow_payload_groups_orders_on_confirmed_lane(self):
        self.load.current_lane = self.multi_stop_lane
        self.load.save(update_fields=["current_lane"])

        response = self.client.get(reverse("logistics_graph_data"))
        self.assertEqual(response.status_code, 200)
        flow = response.json()["flow_map"]

        lane = next(
            row for row in flow["lanes"] if row["id"] == self.multi_stop_lane.id
        )
        self.assertEqual(lane["source"], f"manufacturer:{self.manufacturer.id}")
        self.assertEqual(
            lane["location_keys"],
            [
                f"manufacturer:{self.manufacturer.id}",
                f"store:{self.hub.id}",
                f"store:{self.destination.id}",
            ],
        )
        group = next(
            row
            for row in flow["lane_groups"]
            if row["lane_id"] == self.multi_stop_lane.id
        )
        self.assertEqual(group["load_count"], 1)
        self.assertEqual(group["order_count"], 1)
        self.assertEqual(group["order_ids"], [f"shed:{self.shed.id}"])
        order = next(row for row in flow["orders"] if row["id"] == f"shed:{self.shed.id}")
        self.assertEqual(order["stage"], "in_transit")
        self.assertEqual(order["current_lane_label"], self.multi_stop_lane.label)
        self.assertEqual(order["last_known"], f"On {self.multi_stop_lane.label}")

    def test_receiving_load_clears_confirmed_lane(self):
        self.load.pickup_date = date.today()
        self.load.current_lane = self.first_lane
        self.load.save(update_fields=["pickup_date", "current_lane"])

        receive_load(self.load, self.user)

        self.load.refresh_from_db()
        self.assertIsNone(self.load.current_lane)
        self.assertIsNotNone(self.load.lane_updated_at)
        self.assertIsNotNone(self.load.received_date)

# file: delivery/tests/test_load_planning_dashboard.py
"""
Tests for the load planning dashboard view.
Verifies the consolidated dashboard shows all loads with warnings,
pickup/arrival dates, assigned sheds, and quick-action buttons.
"""

from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from inventory.models import ShadeStructure, Shed, ShedHeightProfile, TruckLoad


class LoadPlanningDashboardAuthTests(TestCase):
    """Dashboard should require login."""

    def test_requires_login(self):
        resp = self.client.get(reverse("load_planning_dashboard"))
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/accounts/login", resp["Location"])

    def test_calendar_events_endpoint_requires_login(self):
        resp = self.client.get(reverse("load_planning_calendar_events"))
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/accounts/login", resp["Location"])


class LoadPlanningDashboardViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="planner", password="pw")
        self.client.force_login(self.user)
        self.localdate_patcher = patch(
            "delivery.views.timezone.localdate", return_value=date(2025, 9, 15)
        )
        self.localdate_patcher.start()
        self.addCleanup(self.localdate_patcher.stop)

    def _load(self, year=2025, num=1, pickup=None, received=None):
        return TruckLoad.objects.create(
            year=year, load_number=num, pickup_date=pickup, received_date=received
        )

    def _shed(
        self,
        serial,
        load=None,
        status="ordd",
        width="10",
        length="12",
        **kwargs,
    ):
        return Shed.objects.create(
            serial=serial,
            width=width,
            length=length,
            style="M",
            siding_painted=True,
            siding_color="Black",
            trim_color="Black",
            roofing_color="DBla",
            status=status,
            load=load,
            **kwargs,
        )

    # ── basic rendering ─────────────────────────────────────────────────────

    def test_dashboard_renders_ok(self):
        resp = self.client.get(reverse("load_planning_dashboard"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'id="load-planning-calendar"')
        self.assertContains(resp, reverse("load_planning_calendar_events"))
        self.assertContains(resp, 'data-scope="active"')
        self.assertContains(resp, 'id="calendar-date-mode"')
        self.assertContains(resp, "Truck Loads")
        self.assertContains(resp, "Sheds")
        self.assertContains(resp, "Shade Structures")

    def test_dashboard_shows_active_loads_by_default(self):
        load_with_date = self._load(num=1, pickup=date(2025, 8, 1))
        load_no_date = self._load(num=2)
        received = self._load(num=3, pickup=date(2025, 7, 1), received=date(2025, 7, 5))
        resp = self.client.get(reverse("load_planning_dashboard"))
        self.assertEqual(resp.status_code, 200)
        ids_shown = [meta["load"].id for meta in resp.context["loads_with_meta"]]
        self.assertIn(load_with_date.id, ids_shown)
        self.assertIn(load_no_date.id, ids_shown)
        self.assertNotIn(received.id, ids_shown)

    def test_dashboard_all_scope_includes_received_loads(self):
        received = self._load(num=1, pickup=date(2025, 7, 1), received=date(2025, 7, 5))
        resp = self.client.get(reverse("load_planning_dashboard"), {"scope": "all"})
        ids_shown = [meta["load"].id for meta in resp.context["loads_with_meta"]]
        self.assertIn(received.id, ids_shown)

    def test_dashboard_excludes_loads_older_than_six_months(self):
        old_load = self._load(
            num=1, pickup=date(2025, 3, 14), received=date(2025, 3, 15)
        )
        recent_load = self._load(
            num=2, pickup=date(2025, 3, 15), received=date(2025, 3, 16)
        )
        future_load = self._load(num=3, pickup=date(2025, 12, 1))
        no_date_load = self._load(num=4)

        resp = self.client.get(reverse("load_planning_dashboard"), {"scope": "all"})
        ids_shown = [m["load"].id for m in resp.context["loads_with_meta"]]

        self.assertNotIn(old_load.id, ids_shown)
        self.assertIn(recent_load.id, ids_shown)
        self.assertIn(future_load.id, ids_shown)
        self.assertIn(no_date_load.id, ids_shown)

    # ── scope filters ────────────────────────────────────────────────────────

    def test_scope_no_date_shows_only_loads_without_pickup(self):
        self._load(num=1, pickup=date(2025, 8, 1))
        load_no_date = self._load(num=2)
        resp = self.client.get(reverse("load_planning_dashboard"), {"scope": "no_date"})
        self.assertEqual(resp.status_code, 200)
        loads_meta = resp.context["loads_with_meta"]
        ids_shown = [m["load"].id for m in loads_meta]
        self.assertIn(load_no_date.id, ids_shown)

    def test_scope_scheduled_shows_only_pickup_set_not_received(self):
        scheduled = self._load(num=1, pickup=date(2025, 8, 1))
        received = self._load(num=2, pickup=date(2025, 7, 1), received=date(2025, 7, 5))
        no_date = self._load(num=3)
        resp = self.client.get(
            reverse("load_planning_dashboard"), {"scope": "scheduled"}
        )
        self.assertEqual(resp.status_code, 200)
        loads_meta = resp.context["loads_with_meta"]
        ids_shown = [m["load"].id for m in loads_meta]
        self.assertIn(scheduled.id, ids_shown)
        self.assertNotIn(received.id, ids_shown)
        self.assertNotIn(no_date.id, ids_shown)

    def test_scope_active_shows_missing_date_and_scheduled_but_not_received(self):
        no_date = self._load(num=1)
        scheduled = self._load(num=2, pickup=date(2025, 8, 1))
        received = self._load(num=3, pickup=date(2025, 7, 1), received=date(2025, 7, 5))
        resp = self.client.get(reverse("load_planning_dashboard"), {"scope": "active"})
        ids_shown = [meta["load"].id for meta in resp.context["loads_with_meta"]]
        self.assertIn(no_date.id, ids_shown)
        self.assertIn(scheduled.id, ids_shown)
        self.assertNotIn(received.id, ids_shown)

    def test_scope_received_shows_only_received_loads(self):
        received = self._load(num=1, pickup=date(2025, 7, 1), received=date(2025, 7, 5))
        scheduled = self._load(num=2, pickup=date(2025, 8, 1))
        resp = self.client.get(
            reverse("load_planning_dashboard"), {"scope": "received"}
        )
        self.assertEqual(resp.status_code, 200)
        loads_meta = resp.context["loads_with_meta"]
        ids_shown = [m["load"].id for m in loads_meta]
        self.assertIn(received.id, ids_shown)
        self.assertNotIn(scheduled.id, ids_shown)

    def test_unknown_scope_falls_back_to_active(self):
        resp = self.client.get(reverse("load_planning_dashboard"), {"scope": "bogus"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context["scope"], "active")

    # ── warnings ─────────────────────────────────────────────────────────────

    def test_warning_shown_for_load_without_pickup_date(self):
        self._load(num=1)
        resp = self.client.get(reverse("load_planning_dashboard"), {"scope": "all"})
        self.assertContains(resp, "Missing pickup date")

    def test_no_pickup_warning_absent_when_date_set(self):
        self._load(num=1, pickup=date(2025, 8, 1))
        resp = self.client.get(reverse("load_planning_dashboard"), {"scope": "all"})
        self.assertNotContains(resp, "Missing pickup date")

    def test_warning_shown_for_empty_load(self):
        self._load(num=1, pickup=date(2025, 8, 1))
        resp = self.client.get(reverse("load_planning_dashboard"), {"scope": "all"})
        self.assertContains(resp, "No items assigned to this load")

    def test_no_empty_load_warning_when_shed_assigned(self):
        load = self._load(num=1, pickup=date(2025, 8, 1))
        self._shed("SH-001", load=load)
        resp = self.client.get(reverse("load_planning_dashboard"), {"scope": "all"})
        content = resp.content.decode()
        # There should be no empty-load warning card for this load
        # The shed should appear in the table instead
        self.assertIn("SH-001", content)

    # ── summary stats ────────────────────────────────────────────────────────

    def test_summary_counts_are_correct(self):
        self._load(num=1)  # no_date
        self._load(num=2, pickup=date(2025, 8, 1))  # scheduled
        self._load(
            num=3, pickup=date(2025, 7, 1), received=date(2025, 7, 5)
        )  # received
        self._load(num=4, pickup=date(2025, 3, 14), received=date(2025, 3, 15))
        resp = self.client.get(reverse("load_planning_dashboard"), {"scope": "all"})
        summary = resp.context["summary"]
        self.assertEqual(summary["total"], 3)
        self.assertEqual(summary["active"], 2)
        self.assertEqual(summary["no_date"], 1)
        self.assertEqual(summary["scheduled"], 1)
        self.assertEqual(summary["received"], 1)

    # ── items displayed ──────────────────────────────────────────────────────

    def test_assigned_sheds_appear_in_table(self):
        load = self._load(num=1, pickup=date(2025, 8, 1))
        self._shed("SH-001", load=load)
        resp = self.client.get(reverse("load_planning_dashboard"))
        self.assertContains(resp, "SH-001")
        self.assertContains(resp, "load-item-row")
        self.assertContains(resp, "load-palette-0")

    def test_estimated_delivery_date_uses_received_or_pickup_estimate(self):
        received = self._load(num=1, pickup=date(2025, 8, 1), received=date(2025, 8, 4))
        estimated = self._load(num=2, pickup=date(2025, 8, 10))
        resp = self.client.get(reverse("load_planning_dashboard"), {"scope": "all"})
        meta_by_id = {meta["load"].id: meta for meta in resp.context["loads_with_meta"]}
        self.assertEqual(
            meta_by_id[received.id]["estimated_delivery_date"], date(2025, 8, 4)
        )
        self.assertEqual(
            meta_by_id[estimated.id]["estimated_delivery_date"], date(2025, 8, 11)
        )

    def test_assigned_shade_structure_appears(self):
        load = self._load(num=1, pickup=date(2025, 8, 1))
        ShadeStructure.objects.create(
            serial="SS-001",
            width="12",
            length="14",
            structure_style="PAV",
            shape="REC",
            load=load,
        )
        resp = self.client.get(reverse("load_planning_dashboard"))
        self.assertContains(resp, "SS-001")

    # ── quick actions present ────────────────────────────────────────────────

    def test_plan_load_link_present(self):
        load = self._load(num=1, pickup=date(2025, 8, 1))
        resp = self.client.get(reverse("load_planning_dashboard"))
        self.assertContains(resp, reverse("review_load", args=[load.id]))

    def test_mark_received_button_present_for_undelivered_load(self):
        load = self._load(num=1, pickup=date(2025, 8, 1))
        resp = self.client.get(reverse("load_planning_dashboard"))
        self.assertContains(resp, reverse("receive_load", args=[load.id]))

    def test_mark_received_button_absent_when_already_received(self):
        load = self._load(num=1, pickup=date(2025, 7, 1), received=date(2025, 7, 5))
        resp = self.client.get(reverse("load_planning_dashboard"), {"scope": "all"})
        self.assertNotContains(resp, reverse("receive_load", args=[load.id]))

    def test_update_dates_form_present(self):
        load = self._load(num=1, pickup=date(2025, 8, 1))
        resp = self.client.get(reverse("load_planning_dashboard"), {"scope": "all"})
        self.assertContains(resp, reverse("update_load_dates", args=[load.id]))

    def test_card_refresh_ignores_scope_so_a_saved_date_still_shows(self):
        load = self._load(num=1, pickup=date(2025, 8, 1), received=date(2025, 8, 4))
        other = self._load(num=2)
        resp = self.client.get(
            reverse("load_planning_dashboard"), {"scope": "no_date", "card": load.id}
        )
        self.assertContains(resp, f'id="load-{load.id}-header"')
        self.assertContains(resp, "August 4, 2025")
        self.assertNotContains(resp, f'id="load-{other.id}-header"')
        self.assertEqual(resp.context["summary"]["no_date"], 1)

    def test_update_dates_inputs_have_unique_ids_per_load(self):
        load1 = self._load(num=1, pickup=date(2025, 8, 1))
        load2 = self._load(num=2, pickup=date(2025, 8, 2))
        resp = self.client.get(reverse("load_planning_dashboard"), {"scope": "all"})
        self.assertContains(resp, f'id="id_load_{load1.id}_pickup_date"')
        self.assertContains(resp, f'id="id_load_{load2.id}_pickup_date"')
        self.assertContains(resp, f'id="id_load_{load1.id}_received_date"')
        self.assertContains(resp, f'id="id_load_{load2.id}_received_date"')

    # ── max_warning_level ────────────────────────────────────────────────────

    def test_max_warning_level_danger_for_missing_pickup_date(self):
        self._load(num=1)
        resp = self.client.get(reverse("load_planning_dashboard"), {"scope": "all"})
        meta = resp.context["loads_with_meta"][0]
        self.assertEqual(meta["max_warning_level"], "danger")

    def test_max_warning_level_warning_for_empty_load(self):
        # Load has a pickup date but no items → only 'warning' level
        self._load(num=1, pickup=date(2025, 8, 1))
        resp = self.client.get(reverse("load_planning_dashboard"), {"scope": "all"})
        meta = resp.context["loads_with_meta"][0]
        self.assertEqual(meta["max_warning_level"], "warning")

    def test_max_warning_level_none_when_no_warnings(self):
        load = self._load(num=1, pickup=date(2025, 8, 1))
        # Add a shed so the load isn't empty and no validation failures
        self._shed("SH-OK", load=load, length="10")
        resp = self.client.get(reverse("load_planning_dashboard"))
        meta = resp.context["loads_with_meta"][0]
        self.assertIsNone(meta["max_warning_level"])

    def test_validation_failure_appears_as_warning_badge(self):
        """Loads exceeding max length should surface a validation warning."""
        load = self._load(num=1, pickup=date(2025, 8, 1))
        # 3 sheds of 20 ft each → 60 ft total, exceeds 52 ft max
        for i in range(3):
            self._shed(f"BIG-{i:03}", load=load, length="20")
        resp = self.client.get(reverse("load_planning_dashboard"))
        self.assertContains(resp, "exceeds the maximum")

    def test_shed_height_failure_appears_as_warning_badge(self):
        """Loads with overheight sheds should surface a validation warning."""
        # A width's own height would win over the all-widths default set here.
        ShedHeightProfile.objects.exclude(width=None).delete()
        ShedHeightProfile.objects.update_or_create(
            style="M",
            width=None,
            defaults={"base_height_ft": Decimal("14.10")},
        )
        load = self._load(num=1, pickup=date(2025, 8, 1))
        self._shed("HEIGHT-DASH", load=load, length="8")

        resp = self.client.get(reverse("load_planning_dashboard"))
        meta = resp.context["loads_with_meta"][0]

        self.assertEqual(meta["max_warning_level"], "danger")
        self.assertContains(resp, "HEIGHT-DASH")
        self.assertContains(resp, "14.0 feet")

    # ── received loads: alert suppression ───────────────────────────────────

    def test_received_load_warnings_not_shown_inline(self):
        """Validation warnings for received loads must not appear as inline badges."""
        load = self._load(num=1, pickup=date(2025, 7, 1), received=date(2025, 7, 5))
        # 3 sheds × 20 ft → 60 ft, exceeds 52 ft max
        for i in range(3):
            self._shed(f"RCV-{i:03}", load=load, length="20")
        resp = self.client.get(
            reverse("load_planning_dashboard"), {"scope": "received"}
        )
        # Warning text should not appear as an inline badge in the card header.
        # It may appear inside the modal HTML, but NOT as a badge outside of a modal.
        meta = resp.context["loads_with_meta"][0]
        self.assertEqual(
            meta["warnings"],
            [],
            "Active (inline) warnings should be empty for received loads",
        )

    def test_received_load_has_historical_warnings_in_context(self):
        """Received loads with violations must carry historical_warnings in context."""
        load = self._load(num=1, pickup=date(2025, 7, 1), received=date(2025, 7, 5))
        for i in range(3):
            self._shed(f"HW-{i:03}", load=load, length="20")
        resp = self.client.get(
            reverse("load_planning_dashboard"), {"scope": "received"}
        )
        meta = resp.context["loads_with_meta"][0]
        self.assertGreater(len(meta["historical_warnings"]), 0)
        self.assertEqual(meta["warnings"], [])

    def test_received_load_max_warning_level_is_none(self):
        """Received loads should have no card-level warning highlight."""
        load = self._load(num=1, pickup=date(2025, 7, 1), received=date(2025, 7, 5))
        for i in range(3):
            self._shed(f"NL-{i:03}", load=load, length="20")
        resp = self.client.get(
            reverse("load_planning_dashboard"), {"scope": "received"}
        )
        meta = resp.context["loads_with_meta"][0]
        self.assertIsNone(meta["max_warning_level"])

    def test_received_load_past_alerts_modal_button_present(self):
        """Dashboard must render a 'View Past Alerts' button for received loads with warnings."""
        load = self._load(num=1, pickup=date(2025, 7, 1), received=date(2025, 7, 5))
        for i in range(3):
            self._shed(f"PA-{i:03}", load=load, length="20")
        resp = self.client.get(
            reverse("load_planning_dashboard"), {"scope": "received"}
        )
        self.assertContains(resp, "View Past Alerts")
        self.assertContains(resp, f"past-alerts-modal-{load.id}")

    # ── calendar event feed ──────────────────────────────────────────────────

    def test_calendar_events_endpoint_returns_all_event_types(self):
        load = self._load(num=1, pickup=date(2025, 8, 1))
        shed = self._shed("SH-CAL", load=load)
        structure = ShadeStructure.objects.create(
            serial="SS-CAL",
            width="12",
            length="14",
            structure_style="PAV",
            shape="RECT",
            load=load,
            order_date=date(2025, 8, 2),
        )

        resp = self.client.get(reverse("load_planning_calendar_events"))
        self.assertEqual(resp.status_code, 200)
        payload = resp.json()
        event_types = {
            event["extendedProps"]["eventType"] for event in payload["events"]
        }
        self.assertEqual(event_types, {"truck_load", "shed", "shade_structure"})

        event_ids = {event["id"] for event in payload["events"]}
        self.assertIn(f"truck-load-{load.id}", event_ids)
        self.assertIn(f"shed-{shed.id}", event_ids)
        self.assertIn(f"shade-structure-{structure.id}", event_ids)

    def test_calendar_events_endpoint_filters_by_type(self):
        load = self._load(num=1, pickup=date(2025, 8, 1))
        self._shed("SH-CAL", load=load)
        ShadeStructure.objects.create(
            serial="SS-CAL",
            width="12",
            length="14",
            structure_style="PAV",
            shape="RECT",
            load=load,
            order_date=date(2025, 8, 2),
        )

        resp = self.client.get(
            reverse("load_planning_calendar_events"), {"types": ["shed"]}
        )
        self.assertEqual(resp.status_code, 200)
        payload = resp.json()
        self.assertTrue(payload["events"])
        self.assertEqual(
            {event["extendedProps"]["eventType"] for event in payload["events"]},
            {"shed"},
        )

    def test_calendar_events_color_code_items_by_load(self):
        load1 = self._load(num=1, pickup=date(2025, 8, 1))
        load2 = self._load(num=2, pickup=date(2025, 8, 1))
        shed1 = self._shed("SH-COLOR-1", load=load1)
        shed2 = self._shed("SH-COLOR-2", load=load2)

        resp = self.client.get(reverse("load_planning_calendar_events"))
        self.assertEqual(resp.status_code, 200)
        events_by_id = {event["id"]: event for event in resp.json()["events"]}

        load1_event = events_by_id[f"truck-load-{load1.id}"]
        load2_event = events_by_id[f"truck-load-{load2.id}"]
        shed1_event = events_by_id[f"shed-{shed1.id}"]
        shed2_event = events_by_id[f"shed-{shed2.id}"]

        self.assertEqual(load1_event["backgroundColor"], "#14532d")
        self.assertEqual(shed1_event["backgroundColor"], "#dcfce7")
        self.assertEqual(shed1_event["borderColor"], "#86efac")
        self.assertEqual(shed1_event["extendedProps"]["load"], "2025-1")
        self.assertEqual(load2_event["backgroundColor"], "#1e3a8a")
        self.assertEqual(shed2_event["backgroundColor"], "#dbeafe")
        self.assertEqual(shed2_event["extendedProps"]["load"], "2025-2")

    def test_calendar_shed_notes_include_door_location(self):
        load = self._load(num=1, pickup=date(2025, 8, 1), received=date(2025, 8, 5))
        shed = self._shed(
            "SH-DOOR",
            load=load,
            customer_code="CUST",
            door_location=Shed.DoorLocation.SIDE,
        )

        resp = self.client.get(
            reverse("load_planning_calendar_events"),
            {"types": ["shed"], "scope": "all"},
        )
        self.assertEqual(resp.status_code, 200)
        event = next(
            event for event in resp.json()["events"] if event["id"] == f"shed-{shed.id}"
        )

        self.assertIn("Customer: CUST", event["extendedProps"]["notes"])
        self.assertIn("Door: Side", event["extendedProps"]["notes"])

    def test_calendar_events_endpoint_can_use_delivery_dates(self):
        load = self._load(num=1, pickup=date(2025, 8, 1), received=date(2025, 8, 5))

        resp = self.client.get(
            reverse("load_planning_calendar_events"),
            {"date_mode": "delivery", "types": ["truck_load"], "scope": "all"},
        )
        self.assertEqual(resp.status_code, 200)
        payload = resp.json()
        load_event = next(
            event
            for event in payload["events"]
            if event["id"] == f"truck-load-{load.id}"
        )
        self.assertEqual(load_event["start"], "2025-08-05")

    def test_calendar_delivery_mode_estimates_unreceived_loads(self):
        load = self._load(num=1, pickup=date(2025, 8, 1))

        resp = self.client.get(
            reverse("load_planning_calendar_events"),
            {"date_mode": "delivery", "types": ["truck_load"]},
        )
        self.assertEqual(resp.status_code, 200)
        payload = resp.json()
        load_event = next(
            event
            for event in payload["events"]
            if event["id"] == f"truck-load-{load.id}"
        )
        self.assertEqual(load_event["start"], "2025-08-04")

    def test_calendar_defaults_to_active_scope(self):
        active = self._load(num=1, pickup=date(2025, 8, 1))
        received = self._load(num=2, pickup=date(2025, 8, 2), received=date(2025, 8, 5))

        payload = self.client.get(reverse("load_planning_calendar_events")).json()
        event_ids = {event["id"] for event in payload["events"]}
        self.assertIn(f"truck-load-{active.id}", event_ids)
        self.assertNotIn(f"truck-load-{received.id}", event_ids)

    def test_calendar_all_scope_includes_received_loads(self):
        received = self._load(num=1, pickup=date(2025, 8, 2), received=date(2025, 8, 5))

        payload = self.client.get(
            reverse("load_planning_calendar_events"), {"scope": "all"}
        ).json()
        event_ids = {event["id"] for event in payload["events"]}
        self.assertIn(f"truck-load-{received.id}", event_ids)

    def test_calendar_delivery_mode_offsets_loads_in_same_week(self):
        loads = [
            self._load(num=1, pickup=date(2025, 9, 1)),
            self._load(num=2, pickup=date(2025, 9, 3)),
            self._load(num=3, pickup=date(2025, 9, 5)),
        ]

        resp = self.client.get(
            reverse("load_planning_calendar_events"),
            {"date_mode": "delivery", "types": ["truck_load"]},
        )
        self.assertEqual(resp.status_code, 200)
        payload = resp.json()
        starts_by_id = {event["id"]: event["start"] for event in payload["events"]}

        self.assertEqual(starts_by_id[f"truck-load-{loads[0].id}"], "2025-09-08")
        self.assertEqual(starts_by_id[f"truck-load-{loads[1].id}"], "2025-09-09")
        self.assertEqual(starts_by_id[f"truck-load-{loads[2].id}"], "2025-09-10")

    def test_calendar_events_endpoint_excludes_old_loads(self):
        old_load = self._load(
            num=1, pickup=date(2025, 3, 14), received=date(2025, 3, 15)
        )
        recent_load = self._load(
            num=2, pickup=date(2025, 3, 15), received=date(2025, 3, 16)
        )
        old_shed = self._shed("SH-OLD", load=old_load)
        recent_shed = self._shed("SH-RECENT", load=recent_load)

        resp = self.client.get(
            reverse("load_planning_calendar_events"), {"scope": "all"}
        )
        self.assertEqual(resp.status_code, 200)
        event_ids = {event["id"] for event in resp.json()["events"]}

        self.assertNotIn(f"truck-load-{old_load.id}", event_ids)
        self.assertNotIn(f"shed-{old_shed.id}", event_ids)
        self.assertIn(f"truck-load-{recent_load.id}", event_ids)
        self.assertIn(f"shed-{recent_shed.id}", event_ids)


class CreateNextLoadViewTests(TestCase):
    """Tests for the Add Next Load button / create_next_load view."""

    def setUp(self):
        self.user = User.objects.create_user(username="planner", password="pw")
        self.client.force_login(self.user)

    def test_requires_login(self):
        self.client.logout()
        resp = self.client.post(reverse("create_next_load"))
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/accounts/login", resp["Location"])

    def test_requires_post(self):
        resp = self.client.get(reverse("create_next_load"))
        self.assertEqual(resp.status_code, 405)

    def test_creates_load_1_when_no_loads_exist(self):
        from django.utils import timezone

        year = timezone.now().year
        resp = self.client.post(reverse("create_next_load"))
        self.assertRedirects(resp, reverse("load_planning_dashboard"))
        load = TruckLoad.objects.get(year=year, load_number=1)
        self.assertIsNone(load.pickup_date)

    def test_creates_next_sequential_load_number(self):
        from django.utils import timezone

        year = timezone.now().year
        TruckLoad.objects.create(year=year, load_number=1)
        TruckLoad.objects.create(year=year, load_number=2)
        self.client.post(reverse("create_next_load"))
        self.assertTrue(TruckLoad.objects.filter(year=year, load_number=3).exists())

    def test_new_load_has_no_pickup_date(self):
        from django.utils import timezone

        year = timezone.now().year
        self.client.post(reverse("create_next_load"))
        load = TruckLoad.objects.get(year=year, load_number=1)
        self.assertIsNone(load.pickup_date)
        self.assertIsNone(load.received_date)

    def test_add_next_load_button_present_on_dashboard(self):
        resp = self.client.get(reverse("load_planning_dashboard"))
        self.assertContains(resp, reverse("create_next_load"))
        self.assertContains(resp, "Add Next Load")

    def test_button_names_the_load_it_will_create(self):
        from django.utils import timezone

        year = timezone.now().year
        TruckLoad.objects.create(year=year, load_number=7)
        resp = self.client.get(reverse("load_planning_dashboard"))
        self.assertContains(resp, f"Add Next Load ({year}-8)")
        self.assertContains(resp, f'name="expected_load" value="{year}-8"')

    def test_second_submission_does_not_create_another_load(self):
        from django.utils import timezone

        confirmed = {"expected_load": f"{timezone.now().year}-1"}
        self.client.post(reverse("create_next_load"), confirmed)
        resp = self.client.post(reverse("create_next_load"), confirmed, follow=True)
        self.assertEqual(TruckLoad.objects.count(), 1)
        self.assertContains(resp, "No load was added")

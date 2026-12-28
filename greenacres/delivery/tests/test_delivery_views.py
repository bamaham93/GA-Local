# file: inventory/tests/test_views.py

from datetime import date
from decimal import Decimal

from django.contrib.auth.models import User
from django.db import IntegrityError, connection, transaction
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from inventory.models import (
    ExtraLoadItem,
    ShadeStructure,
    Shed,
    ShedHeightProfile,
    TruckLoad,
)


class ShedReviewViewTest(TestCase):
    def setUp(self):
        self.reviewer1 = User.objects.create_user(
            username="reviewer1",
            password="pass1",
            first_name="Alice",
            last_name="Smith",
        )
        self.reviewer2 = User.objects.create_user(
            username="reviewer2", password="pass2", first_name="Bob", last_name="Jones"
        )
        self.shed = Shed.objects.create(
            serial="LS000001",
            width="10",
            length="16",
            style="M",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status="inv",
        )

    def test_first_review_marks_correct_user(self):
        self.client.login(username="reviewer1", password="pass1")
        self.client.post(reverse("mark_shed_reviewed", args=[self.shed.id]))
        self.shed.refresh_from_db()
        self.assertEqual(self.shed.reviewed_by_1, self.reviewer1)
        self.assertIsNotNone(self.shed.reviewed_at_1)

    def test_second_review_works_only_for_other_user(self):
        self.shed.reviewed_by_1 = self.reviewer1
        self.shed.save()
        self.client.login(username="reviewer2", password="pass2")
        self.client.post(reverse("mark_shed_reviewed", args=[self.shed.id]))
        self.shed.refresh_from_db()
        self.assertEqual(self.shed.reviewed_by_2, self.reviewer2)
        self.assertIsNotNone(self.shed.reviewed_at_2)

    def test_same_user_cannot_review_twice(self):
        self.shed.reviewed_by_1 = self.reviewer1
        self.shed.save()
        self.client.login(username="reviewer1", password="pass1")
        self.client.post(reverse("mark_shed_reviewed", args=[self.shed.id]))
        self.shed.refresh_from_db()
        self.assertIsNone(self.shed.reviewed_by_2)


class InventoryAuthAndParamsTests(TestCase):
    def test_loads_requires_login(self):
        resp = self.client.get(reverse("loads"))
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/accounts/login", resp["Location"])

    def test_unknown_scope_falls_back_to_scheduled(self):
        u = User.objects.create_user(username="u", password="p")
        self.client.force_login(u)
        TruckLoad.objects.create(year=2025, load_number=1, pickup_date=date(2025, 1, 1))
        resp = self.client.get(reverse("loads"), {"scope": "wat"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context["scope"], "scheduled")


class InventoryLoadsViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="tester", password="pw")
        self.client.force_login(self.user)

    def _load(self, year=2025, num=1, pickup=None, received=None):
        return TruckLoad.objects.create(
            year=year, load_number=num, pickup_date=pickup, received_date=received
        )

    def _shed(self, serial: str, load=None, status="ordd", width="10", length="10"):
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
        )

    def test_default_shows_only_pickup_set_and_not_received(self):
        l1 = self._load(num=1, pickup=date(2025, 8, 1), received=None)
        # invalid: received without pickup
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self._load(num=2, pickup=None, received=date(2025, 8, 5))
        l3 = self._load(num=3, pickup=date(2025, 8, 2), received=date(2025, 8, 5))

        resp = self.client.get(reverse("loads"))
        loads = list(resp.context["truck_loads"])
        self.assertIn(l1, loads)
        self.assertNotIn(l3, loads)

    def test_scope_all_includes_any_with_pickup_set(self):
        l1 = self._load(num=1, pickup=date(2025, 8, 1))
        # invalid: received without pickup
        from django.db import IntegrityError, transaction

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self._load(num=2, pickup=None, received=date(2025, 8, 5))
        l3 = self._load(num=3, pickup=date(2025, 8, 2), received=date(2025, 8, 5))
        resp = self.client.get(reverse("loads"), {"scope": "all"})
        loads = list(resp.context["truck_loads"])
        self.assertIn(l1, loads)
        self.assertIn(l3, loads)

    def test_scope_received_includes_only_received_with_pickup_set(self):
        # invalid: received without pickup
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self._load(num=2, pickup=None, received=date(2025, 8, 5))

        # valid
        l3 = self._load(num=3, pickup=date(2025, 8, 2), received=date(2025, 8, 5))

        resp = self.client.get(reverse("loads"), {"scope": "received"})
        loads = list(resp.context["truck_loads"])
        self.assertIn(l3, loads)

    def test_year_filter(self):
        l2024 = self._load(year=2024, num=1, pickup=date(2024, 1, 1))
        l2025 = self._load(year=2025, num=1, pickup=date(2025, 1, 1))
        resp = self.client.get(reverse("loads"), {"year": "2024", "scope": "all"})
        loads = list(resp.context["truck_loads"])
        self.assertIn(l2024, loads)
        self.assertNotIn(l2025, loads)

    def test_ordering_newest_first(self):
        l1 = self._load(2024, 1, pickup=date(2024, 1, 1))
        l2 = self._load(2025, 2, pickup=date(2025, 1, 1))
        l3 = self._load(2025, 3, pickup=date(2025, 2, 1))
        resp = self.client.get(reverse("loads"))
        loads = list(resp.context["truck_loads"])
        self.assertEqual(loads, [l3, l2, l1])

    def test_ready_to_load_filters_valid_statuses(self):
        self._load(2025, 10, pickup=date(2025, 8, 1))
        s1 = self._shed("A", status="toord")
        s2 = self._shed("B", status="ordd")
        s3 = self._shed("C", status="inv")
        resp = self.client.get(reverse("loads"))
        ready = set(resp.context["ready_to_load"])
        self.assertIn(s1, ready)
        self.assertIn(s2, ready)
        self.assertNotIn(s3, ready)


# file: delivery/tests/test_views.py


class DeliveryLoadListViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="planner2", password="pw")
        self.client.force_login(self.user)

    def _load(self, year, num, pickup=None, received=None):
        return TruckLoad.objects.create(
            year=year, load_number=num, pickup_date=pickup, received_date=received
        )

    def test_ordering_newest_first(self):
        l1 = self._load(2024, 1, pickup=date(2024, 1, 1))
        l2 = self._load(2025, 2, pickup=date(2025, 1, 1))
        l3 = self._load(2025, 3, pickup=date(2025, 2, 1))
        resp = self.client.get(reverse("loads"))
        loads = list(resp.context["truck_loads"])
        self.assertEqual(loads, [l3, l2, l1])

    def test_scope_and_pickup_requirement(self):
        sched = self._load(2025, 1, pickup=date(2025, 8, 1))
        recv = self._load(2025, 3, pickup=date(2025, 8, 2), received=date(2025, 8, 5))
        resp = self.client.get(reverse("loads"))  # default scheduled
        self.assertIn(sched, list(resp.context["truck_loads"]))
        self.assertNotIn(recv, list(resp.context["truck_loads"]))
        resp_all = self.client.get(reverse("loads"), {"scope": "all"})
        loads_all = list(resp_all.context["truck_loads"])
        self.assertIn(sched, loads_all)
        self.assertIn(recv, loads_all)
        resp_recv = self.client.get(reverse("loads"), {"scope": "received"})
        loads_recv = list(resp_recv.context["truck_loads"])
        self.assertIn(recv, loads_recv)
        self.assertNotIn(sched, loads_recv)

    def test_year_filter(self):
        l2024 = self._load(2024, 1, pickup=date(2024, 1, 1))
        l2025 = self._load(2025, 1, pickup=date(2025, 1, 1))
        resp = self.client.get(reverse("loads"), {"year": "2024", "scope": "all"})
        loads = list(resp.context["truck_loads"])
        self.assertIn(l2024, loads)
        self.assertNotIn(l2025, loads)


class ReassignShedHttpTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="planner", password="pw")
        self.client.force_login(self.user)
        self.load = TruckLoad.objects.create(
            year=2025, load_number=99, pickup_date=date(2025, 8, 20)
        )
        self.shed = Shed.objects.create(
            serial="RS-001",
            width="10",
            length="10",
            style="M",
            siding_painted=True,
            siding_color="Black",
            trim_color="Black",
            roofing_color="DBla",
            status="ordd",
        )

    def test_get_not_allowed(self):
        resp = self.client.get(reverse("reassign_shed", args=[self.shed.id, "top"]))
        self.assertEqual(resp.status_code, 405)

    def test_invalid_deck_returns_400(self):
        resp = self.client.post(reverse("reassign_shed", args=[self.shed.id, "bogus"]))
        self.assertEqual(resp.status_code, 400)

    def test_missing_referer_returns_400(self):
        resp = self.client.post(
            reverse("reassign_shed", args=[self.shed.id, "top"])
        )  # no HTTP_REFERER
        self.assertEqual(resp.status_code, 400)

    def test_assign_top_sets_deck_and_load(self):
        url = reverse("reassign_shed", args=[self.shed.id, "top"])
        referer = f"/delivery/loads/{self.load.id}/review/"
        resp = self.client.post(url, HTTP_REFERER=referer)
        self.assertEqual(resp.status_code, 200)
        self.shed.refresh_from_db()
        self.assertEqual(self.shed.planner_assigned_deck, "top")
        self.assertEqual(self.shed.load_id, self.load.id)
        self.assertEqual(self.shed.pickup_date, self.load.pickup_date)

    def test_assign_top_sets_deck_and_load_with_posted_load_id(self):
        url = reverse("reassign_shed", args=[self.shed.id, "top"])
        resp = self.client.post(url, {"load_id": str(self.load.id)})
        self.assertEqual(resp.status_code, 200)
        self.shed.refresh_from_db()
        self.assertEqual(self.shed.planner_assigned_deck, "top")
        self.assertEqual(self.shed.load_id, self.load.id)
        self.assertEqual(self.shed.pickup_date, self.load.pickup_date)

    def test_reassign_to_different_load_updates_pickup_date(self):
        other_load = TruckLoad.objects.create(
            year=2025, load_number=100, pickup_date=date(2025, 8, 27)
        )
        self.shed.load = self.load
        self.shed.pickup_date = self.load.pickup_date
        self.shed.save()

        url = reverse("reassign_shed", args=[self.shed.id, "top"])
        resp = self.client.post(url, {"load_id": str(other_load.id)})
        self.assertEqual(resp.status_code, 200)
        self.shed.refresh_from_db()
        self.assertEqual(self.shed.load_id, other_load.id)
        self.assertEqual(self.shed.pickup_date, other_load.pickup_date)

    def test_unassign_clears_deck_and_load(self):
        # prime state
        self.shed.planner_assigned_deck = "lower"
        self.shed.load = self.load
        self.shed.save()

        resp = self.client.post(
            reverse("reassign_shed", args=[self.shed.id, "unassigned"])
        )
        self.assertEqual(resp.status_code, 200)
        self.shed.refresh_from_db()
        self.assertIsNone(self.shed.planner_assigned_deck)
        self.assertIsNone(self.shed.load)


class ReviewLoadViewTests(TestCase):
    """Tests for review_load view, including N+1 query optimization."""

    def setUp(self):
        self.user = User.objects.create_user(username="planner", password="pw")
        self.client.force_login(self.user)
        self.load = TruckLoad.objects.create(
            year=2025, load_number=100, pickup_date=date(2025, 9, 1)
        )

    def _create_shed(
        self,
        serial,
        length="10",
        width="10",
        load=None,
        deck=None,
        customer_code="",
        **kwargs,
    ):
        """Helper to create a shed for testing."""
        defaults = dict(
            serial=serial,
            width=width,
            length=length,
            style="M",
            siding_painted=True,
            siding_color="Black",
            trim_color="Black",
            roofing_color="DBla",
            status="ordd",
            load=load,
            planner_assigned_deck=deck,
            customer_code=customer_code,
        )
        defaults.update(kwargs)
        return Shed.objects.create(**defaults)

    def test_review_load_auto_assigns_unassigned_sheds(self):
        """Sheds without planner_assigned_deck should be auto-assigned."""
        # Create sheds without deck assignment
        s1 = self._create_shed("TEST-001", length="8", load=self.load)
        s2 = self._create_shed("TEST-002", length="6", load=self.load)
        s3 = self._create_shed("TEST-003", length="10", load=self.load)

        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)

        # Verify sheds were assigned to decks
        s1.refresh_from_db()
        s2.refresh_from_db()
        s3.refresh_from_db()

        # All should be assigned (either top or lower)
        self.assertIsNotNone(s1.planner_assigned_deck)
        self.assertIsNotNone(s2.planner_assigned_deck)
        self.assertIsNotNone(s3.planner_assigned_deck)

    def test_review_load_treats_to_order_sheds_as_unassigned_ready_to_load(self):
        to_order_shed = self._create_shed(
            "TOORD-001",
            status=Shed.Status.TO_ORDER,
            load=None,
        )
        ordered_shed = self._create_shed(
            "ORD-001",
            status=Shed.Status.ORDERED,
            load=None,
        )
        wishlist_shed = self._create_shed(
            "WISH-001",
            status=Shed.Status.WISH_LIST,
            load=None,
        )

        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)

        unassigned_sheds = set(resp.context["unassigned_sheds"])
        self.assertIn(to_order_shed, unassigned_sheds)
        self.assertIn(ordered_shed, unassigned_sheds)
        self.assertNotIn(wishlist_shed, unassigned_sheds)
        self.assertContains(resp, "To Order")

    def test_review_load_respects_manual_assignments(self):
        """Sheds with manual deck assignments should not be changed."""
        s1 = self._create_shed("TEST-004", length="8", load=self.load, deck="lower")
        s2 = self._create_shed("TEST-005", length="6", load=self.load, deck="top")

        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)

        s1.refresh_from_db()
        s2.refresh_from_db()

        # Manual assignments should be preserved
        self.assertEqual(s1.planner_assigned_deck, "lower")
        self.assertEqual(s2.planner_assigned_deck, "top")

    def test_review_load_extra_items_can_move_to_planned_load(self):
        extra_item = ExtraLoadItem.objects.create(
            name="Patio Chairs", serial="CHAIRS-1", load=self.load
        )
        other_planned_load = TruckLoad.objects.create(
            year=2025, load_number=101, pickup_date=date(2025, 9, 2)
        )
        received_load = TruckLoad.objects.create(
            year=2025,
            load_number=102,
            pickup_date=date(2025, 9, 3),
            received_date=date(2025, 9, 5),
        )

        response = self.client.get(reverse("review_load", args=[self.load.id]))

        self.assertContains(response, 'id="extra-load-item-plan-modal"')
        self.assertContains(response, "Move to planned load")
        self.assertContains(response, f'data-item-id="{extra_item.id}"')
        self.assertContains(response, f'data-load-id="{self.load.id}"')
        self.assertContains(response, f'data-load-id="{other_planned_load.id}"')
        self.assertNotContains(response, f'data-load-id="{received_load.id}"')

    def test_review_load_refreshes_panels_after_extra_item_moves(self):
        TruckLoad.objects.create(
            year=2025, load_number=101, pickup_date=date(2025, 9, 2)
        )

        response = self.client.get(reverse("review_load", args=[self.load.id]))

        self.assertContains(response, 'id="extra-load-item-plan-modal"')
        self.assertContains(
            response,
            "document.addEventListener('extra-load-item:assigned', refreshDeckPanels)",
        )

    def test_review_load_uses_minimal_queries(self):
        """Test that review_load doesn't cause N+1 queries with bulk_update."""
        # Create multiple sheds that need auto-assignment
        for i in range(5):
            self._create_shed(f"TEST-{i:03d}", length="6", load=self.load)

        with CaptureQueriesContext(connection) as queries:
            resp = self.client.get(reverse("review_load", args=[self.load.id]))
            self.assertEqual(resp.status_code, 200)

        # Count UPDATE queries
        update_queries = [q for q in queries.captured_queries if "UPDATE" in q["sql"]]

        # Should have at most 1 bulk UPDATE for sheds, not 5 individual UPDATEs
        # (There might be other UPDATE queries for sessions, etc.)
        shed_table = Shed._meta.db_table
        shed_updates = [q for q in update_queries if shed_table in q["sql"].lower()]
        self.assertLessEqual(
            len(shed_updates),
            1,
            f"Expected at most 1 UPDATE query for sheds, got {len(shed_updates)}",
        )

    def test_review_load_includes_drag_drop_help_and_progress(self):
        self._create_shed(
            "TEST-900", length="8", load=self.load, deck="top", customer_code="CUST900"
        )

        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)

        self.assertContains(resp, "Drag sheds between deck lists")
        self.assertContains(resp, 'id="assignment-alert"')
        self.assertContains(resp, 'id="top-deck-progress"')
        self.assertContains(resp, 'id="lower-deck-progress"')
        self.assertContains(resp, 'style="width: 90.00%"')
        # An 8 ft Signature shed also has six inches of eaves at each end.
        self.assertAlmostEqual(float(resp.context["total_remaining"]), 44)
        self.assertAlmostEqual(float(resp.context["top_remaining"]), 1)
        self.assertEqual(resp.context["lower_remaining"], Decimal("43"))
        self.assertContains(resp, 'class="drag-handle')
        self.assertContains(resp, "Customer: CUST900")

    def test_review_load_shows_shed_planning_code_next_to_customer(self):
        self._create_shed(
            "TEST-910",
            length="12",
            width="10",
            load=self.load,
            deck="top",
            customer_code="CUST910",
            style="AFram",
            NED=True,
        )
        self._create_shed(
            "TEST-911",
            length="8",
            width="10",
            customer_code="CUST911",
            style="M",
        )

        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)

        self.assertContains(resp, "TEST-910 — Customer: CUST910 — SPNEDAF1012")
        self.assertContains(resp, "TEST-911 — Customer: CUST911 — SPM108")

    def test_review_load_shows_contained_kit_with_checklist_panel(self):
        container = self._create_shed(
            "TEST-920",
            length="12",
            width="10",
            load=self.load,
            deck="lower",
            customer_code="CUST920",
        )
        contained_kit = self._create_shed(
            "TEST-921",
            length="8",
            width="8",
            load=None,
            kit_length="8",
            contained_in_shed=container,
            customer_code="KIT921",
        )

        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)

        self.assertContains(resp, contained_kit.serial)
        self.assertContains(resp, "Contained Kit")
        self.assertContains(
            resp,
            reverse("checklist_panel_fragment", args=["shed", contained_kit.id]),
        )
        self.assertAlmostEqual(float(resp.context["total_used"]), 13.5)

    def test_review_load_top_deck_overhang_warning_state(self):
        """An 11 ft shed (11.5 ft effective) on the top deck is in the warning/overhang zone."""
        self._create_shed("TEST-901", length="11", load=self.load, deck="top")

        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)

        self.assertContains(resp, 'id="top-deck-progress"')
        # 11.5 ft > 10 ft but ≤ 16 ft → warning (yellow), not danger (red)
        self.assertContains(resp, "bg-warning")
        self.assertNotContains(resp, "bg-danger")

    def test_review_load_top_deck_critical_over_16ft(self):
        """A shed over 16 ft effective on the top deck should show bg-danger."""
        self._create_shed("TEST-902", length="17", load=self.load, deck="top")

        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)

        self.assertContains(resp, 'id="top-deck-progress"')
        # 17 ft > 16 ft -> critical (red)
        self.assertContains(resp, "bg-danger")

    def test_review_load_top_deck_normal_is_blue(self):
        """A shed within 10 ft on the top deck should show bg-primary (blue)."""
        self._create_shed("TEST-903", length="8", load=self.load, deck="top")

        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)

        # 8 ft <= 10 ft -> normal blue on the top-deck progress bar specifically
        self.assertRegex(
            resp.content.decode(),
            r'id="top-deck-progress"[^>]*class="[^"]*\bbg-primary\b"',
        )

    def test_review_load_top_deck_overflow_applied_to_lower(self):
        """Top deck overhang should increase effective_lower_used in context."""
        # 12 ft shed -> overflow = 2 ft beyond 10 ft
        self._create_shed("TOP-001", length="12", load=self.load, deck="top")
        # 10 ft shed on lower deck
        self._create_shed("LOW-001", length="10", load=self.load, deck="lower")

        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)

        # Lower allocation includes 2 ft overhang and 6 in clearance, plus
        # six inches of eaves at each end of both Signature sheds.
        self.assertAlmostEqual(float(resp.context["top_used"]), 13)
        self.assertAlmostEqual(float(resp.context["lower_used"]), 14.5)
        self.assertAlmostEqual(float(resp.context["effective_lower_used"]), 14.5)
        self.assertAlmostEqual(float(resp.context["top_remaining"]), -3)
        self.assertAlmostEqual(float(resp.context["lower_remaining"]), 28.5)
        self.assertAlmostEqual(float(resp.context["total_remaining"]), 28.5)

    def test_review_load_shows_dates_form(self):
        """The review_load page should display the dates form with current values."""
        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)
        self.assertIn("dates_form", resp.context)
        self.assertContains(resp, "Pickup Date")
        self.assertContains(resp, "Received Date")
        self.assertContains(resp, 'action="')

    def test_review_load_dates_form_prefills_db_value(self):
        """Saved DB date should render as input value, not placeholder text."""
        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'name="pickup_date"')
        self.assertContains(resp, 'value="2025-09-01"')

    def test_review_load_passes_validation_warnings_to_context(self):
        """review_load must include a validation_warnings key in context."""
        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)
        self.assertIn("validation_warnings", resp.context)

    def test_review_load_shows_modal_trigger_when_load_exceeds_length(self):
        """When a load exceeds max length, review_load should render a modal trigger button."""
        # 3 sheds × 20 ft → 60 ft total, exceeds 52 ft max
        for i in range(3):
            self._create_shed(f"OVR-{i:03}", length="20", load=self.load, deck="lower")
        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "View Load Alerts")
        self.assertContains(resp, "validation-alerts-modal")

    def test_review_load_shows_modal_trigger_when_shed_exceeds_height(self):
        # A width's own height would win over the all-widths default set here.
        ShedHeightProfile.objects.exclude(width=None).delete()
        ShedHeightProfile.objects.update_or_create(
            style="M",
            width=None,
            defaults={"base_height_ft": Decimal("14.10")},
        )
        self._create_shed("HEIGHT-ALERT", length="8", load=self.load, deck="lower")

        resp = self.client.get(reverse("review_load", args=[self.load.id]))

        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "View Load Alerts")
        self.assertContains(resp, "HEIGHT-ALERT")
        self.assertContains(resp, "14.0 feet")

    def test_review_load_no_modal_trigger_when_no_warnings(self):
        """When there are no validation warnings, no modal trigger button should appear."""
        self._create_shed("FINE-001", length="8", load=self.load, deck="top")
        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, "View Load Alerts")

    def test_review_load_contains_deck_panels_wrapper(self):
        """review_load page must include the #deck-panels wrapper for HTMX partial refresh."""
        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'id="deck-panels"')

    def test_review_load_uses_htmx_partial_refresh_not_location_reload(self):
        """The drag/drop JS must use htmx.ajax for partial refresh, not location.reload()."""
        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)
        content = resp.content.decode()
        # The time zone check on every page may reload once, before anything is shown.
        time_zone_check = render_to_string(
            "partials/local_time.html", request=resp.wsgi_request
        ).strip()
        self.assertEqual(content.count(time_zone_check), 1)
        self.assertNotIn("location.reload()", content.replace(time_zone_check, ""))
        self.assertIn("htmx.ajax", content)

    def test_review_load_shows_mark_ordered_action(self):
        resp = self.client.get(reverse("review_load", args=[self.load.id]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, reverse("mark_load_ordered", args=[self.load.id]))
        self.assertContains(resp, "Mark Load Ordered")


class MarkLoadOrderedViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="ordering", password="pw")
        self.client.force_login(self.user)
        self.load = TruckLoad.objects.create(year=2025, load_number=300)

    def _create_shed(self, serial, **kwargs):
        defaults = dict(
            serial=serial,
            width="10",
            length="16",
            style="M",
            siding_painted=True,
            siding_color="Black",
            trim_color="Black",
            roofing_color="DBla",
            status=Shed.Status.TO_ORDER,
        )
        defaults.update(kwargs)
        return Shed.objects.create(**defaults)

    def test_post_marks_load_and_structures_ordered_without_touching_extra_items(self):
        ordered_date = timezone.localdate()
        shed = self._create_shed("TO-ORDER-1", load=self.load)
        already_ordered = self._create_shed(
            "ORDERED-1", load=self.load, status=Shed.Status.ORDERED
        )
        container = self._create_shed("CONTAINER", load=self.load)
        contained_shed = self._create_shed("CONTAINED", contained_in_shed=container)
        shade_structure = ShadeStructure.objects.create(
            serial="CL25001",
            customer_code="CUST",
            width="12",
            length="16",
            structure_style=ShadeStructure.StructureStyle.PAVILION,
            shape=ShadeStructure.Shape.RECTANGLE,
            load=self.load,
        )
        contained_shade = ShadeStructure.objects.create(
            serial="CL25002",
            width="10",
            length="10",
            structure_style=ShadeStructure.StructureStyle.PERGOLA,
            shape=ShadeStructure.Shape.RECTANGLE,
            contained_in_shed=container,
        )
        extra_item = ExtraLoadItem.objects.create(
            name="Patio Set",
            category=ExtraLoadItem.Category.FURNITURE,
            serial="FURN-1",
            customer_code="abc123",
            load=self.load,
        )

        resp = self.client.post(reverse("mark_load_ordered", args=[self.load.id]))

        self.assertRedirects(resp, reverse("review_load", args=[self.load.id]))
        self.load.refresh_from_db()
        shed.refresh_from_db()
        already_ordered.refresh_from_db()
        container.refresh_from_db()
        contained_shed.refresh_from_db()
        shade_structure.refresh_from_db()
        contained_shade.refresh_from_db()
        extra_item.refresh_from_db()

        self.assertTrue(self.load.ordered)
        self.assertEqual(self.load.order_date, ordered_date)
        for item in (shed, already_ordered, container, contained_shed):
            self.assertEqual(item.status, Shed.Status.ORDERED)
            self.assertEqual(item.order_date, ordered_date)
        self.assertEqual(shade_structure.order_date, ordered_date)
        self.assertEqual(contained_shade.order_date, ordered_date)
        self.assertEqual(extra_item.category, ExtraLoadItem.Category.FURNITURE)
        self.assertEqual(extra_item.name, "Patio Set")
        self.assertEqual(extra_item.customer_code, "ABC123")

    def test_get_not_allowed(self):
        resp = self.client.get(reverse("mark_load_ordered", args=[self.load.id]))
        self.assertEqual(resp.status_code, 405)

    def test_post_dates_structures_added_after_load_was_already_ordered(self):
        ordered_date = date(2025, 7, 1)
        self.load.order_date = ordered_date
        self.load.save()
        shed = self._create_shed(
            "LATE-SHED",
            load=self.load,
            status=Shed.Status.ORDERED,
            order_date=None,
        )
        shade_structure = ShadeStructure.objects.create(
            serial="CL25003",
            width="12",
            length="16",
            structure_style=ShadeStructure.StructureStyle.PAVILION,
            shape=ShadeStructure.Shape.RECTANGLE,
            load=self.load,
            order_date=None,
        )

        resp = self.client.post(reverse("mark_load_ordered", args=[self.load.id]))

        self.assertRedirects(resp, reverse("review_load", args=[self.load.id]))
        shed.refresh_from_db()
        shade_structure.refresh_from_db()
        self.assertEqual(shed.order_date, timezone.localdate())
        self.assertEqual(shade_structure.order_date, timezone.localdate())


class UpdateLoadDatesViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="planner3", password="pw")
        self.client.force_login(self.user)
        self.load = TruckLoad.objects.create(
            year=2025, load_number=200, pickup_date=date(2025, 6, 1)
        )

    def test_get_not_allowed(self):
        resp = self.client.get(reverse("update_load_dates", args=[self.load.id]))
        self.assertEqual(resp.status_code, 405)

    def test_update_pickup_date(self):
        resp = self.client.post(
            reverse("update_load_dates", args=[self.load.id]),
            {"order_date": "", "pickup_date": "2025-07-15", "received_date": ""},
        )
        self.assertRedirects(resp, reverse("review_load", args=[self.load.id]))
        self.load.refresh_from_db()
        self.assertEqual(self.load.pickup_date, date(2025, 7, 15))

    def test_update_dates_accepts_us_format(self):
        resp = self.client.post(
            reverse("update_load_dates", args=[self.load.id]),
            {
                "order_date": "",
                "pickup_date": "07-20-2025",
                "received_date": "07-22-2025",
            },
        )
        self.assertRedirects(resp, reverse("review_load", args=[self.load.id]))
        self.load.refresh_from_db()
        self.assertEqual(self.load.pickup_date, date(2025, 7, 20))
        self.assertEqual(self.load.received_date, date(2025, 7, 22))

    def test_update_dates_accepts_us_slash_format(self):
        resp = self.client.post(
            reverse("update_load_dates", args=[self.load.id]),
            {
                "order_date": "",
                "pickup_date": "07/20/2025",
                "received_date": "07/22/2025",
            },
        )
        self.assertRedirects(resp, reverse("review_load", args=[self.load.id]))
        self.load.refresh_from_db()
        self.assertEqual(self.load.pickup_date, date(2025, 7, 20))
        self.assertEqual(self.load.received_date, date(2025, 7, 22))

    def test_update_both_dates(self):
        resp = self.client.post(
            reverse("update_load_dates", args=[self.load.id]),
            {
                "order_date": "",
                "pickup_date": "2025-08-01",
                "received_date": "2025-08-05",
            },
        )
        self.assertRedirects(resp, reverse("review_load", args=[self.load.id]))
        self.load.refresh_from_db()
        self.assertEqual(self.load.pickup_date, date(2025, 8, 1))
        self.assertEqual(self.load.received_date, date(2025, 8, 5))

    def test_invalid_dates_does_not_update(self):
        """received_date before pickup_date should not save (form validation)."""
        original_pickup = self.load.pickup_date
        resp = self.client.post(
            reverse("update_load_dates", args=[self.load.id]),
            {
                "order_date": "",
                "pickup_date": "2025-08-05",
                "received_date": "2025-08-01",
            },
        )
        self.assertRedirects(resp, reverse("review_load", args=[self.load.id]))
        self.load.refresh_from_db()
        self.assertEqual(self.load.pickup_date, original_pickup)

    def autosave(self, data):
        return self.client.post(
            reverse("update_load_dates", args=[self.load.id]),
            data,
            headers={"Accept": "application/json"},
        )

    def test_dates_without_order_fields_keep_the_order(self):
        """The planning dashboard only posts pickup and received dates."""
        self.load.ordered = True
        self.load.order_date = date(2025, 5, 1)
        self.load.save()

        resp = self.autosave({"pickup_date": "2025-07-15", "received_date": ""})

        self.assertEqual(resp.status_code, 200)
        self.load.refresh_from_db()
        self.assertEqual(self.load.pickup_date, date(2025, 7, 15))
        self.assertTrue(self.load.ordered)
        self.assertEqual(self.load.order_date, date(2025, 5, 1))

    def test_unchecking_ordered_is_saved(self):
        self.load.ordered = True
        self.load.order_date = date(2025, 5, 1)
        self.load.save()

        resp = self.autosave(
            {
                "order_date": "2025-05-01",
                "pickup_date": "2025-06-01",
                "received_date": "",
            }
        )

        self.assertIs(resp.json()["values"]["ordered"], False)
        self.load.refresh_from_db()
        self.assertFalse(self.load.ordered)
        self.assertEqual(self.load.order_date, date(2025, 5, 1))

    def test_autosave_returns_the_filled_in_order_date(self):
        resp = self.autosave(
            {
                "ordered": "on",
                "order_date": "",
                "pickup_date": "2025-06-01",
                "received_date": "",
            }
        )

        self.assertEqual(
            resp.json()["values"],
            {
                "ordered": True,
                "order_date": timezone.localdate().isoformat(),
                "pickup_date": "2025-06-01",
                "received_date": None,
            },
        )

    def test_autosave_explains_rejected_dates(self):
        for pickup, message in (
            ("2025-08-05", "Received Date: Cannot be before the pickup date."),
            ("", "Received Date: Set the pickup date first."),
        ):
            with self.subTest(pickup=pickup):
                resp = self.autosave(
                    {
                        "order_date": "",
                        "pickup_date": pickup,
                        "received_date": "2025-08-01",
                    }
                )
                self.assertEqual(resp.status_code, 400)
                self.assertEqual(resp.json()["message"].lower(), message.lower())
        self.load.refresh_from_db()
        self.assertIsNone(self.load.received_date)

    def test_404_for_nonexistent_load(self):
        resp = self.client.post(
            reverse("update_load_dates", args=[99999]),
            {"order_date": "", "pickup_date": "2025-08-01"},
        )
        self.assertEqual(resp.status_code, 404)

    def test_setting_ordered_with_order_date_marks_to_order_sheds_ordered(self):
        shed = Shed.objects.create(
            serial="FORM-ORDER-1",
            width="10",
            length="16",
            style="M",
            siding_painted=True,
            siding_color="Black",
            trim_color="Black",
            roofing_color="DBla",
            status=Shed.Status.TO_ORDER,
            load=self.load,
        )

        resp = self.client.post(
            reverse("update_load_dates", args=[self.load.id]),
            {
                "ordered": "on",
                "order_date": "2025-07-01",
                "pickup_date": "2025-07-15",
                "received_date": "",
            },
        )

        self.assertRedirects(resp, reverse("review_load", args=[self.load.id]))
        self.load.refresh_from_db()
        shed.refresh_from_db()
        self.assertTrue(self.load.ordered)
        self.assertEqual(self.load.order_date, date(2025, 7, 1))
        self.assertEqual(shed.order_date, date(2025, 7, 1))
        self.assertEqual(shed.status, Shed.Status.ORDERED)

    def test_setting_ordered_without_order_date_autofills_today(self):
        shed = Shed.objects.create(
            serial="FORM-ORDER-2",
            width="10",
            length="16",
            style="M",
            siding_painted=True,
            siding_color="Black",
            trim_color="Black",
            roofing_color="DBla",
            status=Shed.Status.TO_ORDER,
            load=self.load,
        )

        resp = self.client.post(
            reverse("update_load_dates", args=[self.load.id]),
            {
                "ordered": "on",
                "order_date": "",
                "pickup_date": "",
                "received_date": "",
            },
        )

        self.assertRedirects(resp, reverse("review_load", args=[self.load.id]))
        self.load.refresh_from_db()
        shed.refresh_from_db()
        self.assertTrue(self.load.ordered)
        self.assertEqual(self.load.order_date, timezone.localdate())
        self.assertEqual(shed.order_date, timezone.localdate())
        self.assertEqual(shed.status, Shed.Status.ORDERED)

    def test_order_date_without_ordered_flag_does_not_mark_structures_ordered(self):
        shed = Shed.objects.create(
            serial="FORM-ORDER-3",
            width="10",
            length="16",
            style="M",
            siding_painted=True,
            siding_color="Black",
            trim_color="Black",
            roofing_color="DBla",
            status=Shed.Status.TO_ORDER,
            load=self.load,
        )

        resp = self.client.post(
            reverse("update_load_dates", args=[self.load.id]),
            {
                "order_date": "2025-07-01",
                "pickup_date": "2025-07-15",
                "received_date": "",
            },
        )

        self.assertRedirects(resp, reverse("review_load", args=[self.load.id]))
        self.load.refresh_from_db()
        shed.refresh_from_db()
        self.assertFalse(self.load.ordered)
        self.assertEqual(self.load.order_date, date(2025, 7, 1))
        self.assertIsNone(shed.order_date)
        self.assertEqual(shed.status, Shed.Status.TO_ORDER)


class MakeLoadViewTests(TestCase):
    """Tests for the /delivery/make_load form page."""

    def setUp(self):
        self.user = User.objects.create_user(username="loader", password="pw")
        self.client.force_login(self.user)

    def test_requires_login(self):
        self.client.logout()
        resp = self.client.get(reverse("make_load"))
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/accounts/login", resp["Location"])

    def test_get_renders_form(self):
        resp = self.client.get(reverse("make_load"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Create New Load")
        self.assertIn("form", resp.context)

    def test_get_prefills_current_year_and_next_number(self):
        from django.utils import timezone

        year = timezone.now().year
        TruckLoad.objects.create(year=year, load_number=3)
        resp = self.client.get(reverse("make_load"))
        self.assertEqual(resp.status_code, 200)
        form = resp.context["form"]
        self.assertEqual(form.initial["year"], year)
        self.assertEqual(form.initial["load_number"], 4)

    def test_get_starts_at_1_when_no_loads(self):
        from django.utils import timezone

        year = timezone.now().year
        TruckLoad.objects.filter(year=year).delete()
        resp = self.client.get(reverse("make_load"))
        self.assertEqual(resp.context["form"].initial["load_number"], 1)

    def test_post_creates_load_and_redirects_to_review(self):
        from django.utils import timezone

        year = timezone.now().year
        resp = self.client.post(
            reverse("make_load"),
            {"year": year, "load_number": 1},
        )
        load = TruckLoad.objects.get(year=year, load_number=1)
        self.assertRedirects(resp, reverse("review_load", args=[load.id]))

    def test_post_with_dates_saves_them(self):
        from django.utils import timezone

        year = timezone.now().year
        self.client.post(
            reverse("make_load"),
            {
                "year": year,
                "load_number": 1,
                "pickup_date": "2026-06-01",
                "received_date": "2026-06-03",
            },
        )
        load = TruckLoad.objects.get(year=year, load_number=1)
        from datetime import date

        self.assertEqual(load.pickup_date, date(2026, 6, 1))
        self.assertEqual(load.received_date, date(2026, 6, 3))

    def test_post_duplicate_load_shows_error(self):
        from django.utils import timezone

        year = timezone.now().year
        TruckLoad.objects.create(year=year, load_number=1)
        resp = self.client.post(
            reverse("make_load"),
            {"year": year, "load_number": 1},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.context["form"].is_valid())

    def test_post_received_before_pickup_shows_error(self):
        from django.utils import timezone

        year = timezone.now().year
        resp = self.client.post(
            reverse("make_load"),
            {
                "year": year,
                "load_number": 5,
                "pickup_date": "2026-06-05",
                "received_date": "2026-06-01",
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.context["form"].is_valid())
        self.assertEqual(TruckLoad.objects.filter(year=year, load_number=5).count(), 0)

    def test_post_notes_saved(self):
        from django.utils import timezone

        year = timezone.now().year
        self.client.post(
            reverse("make_load"),
            {"year": year, "load_number": 1, "notes": "Special load"},
        )
        load = TruckLoad.objects.get(year=year, load_number=1)
        self.assertEqual(load.notes, "Special load")


class NextLoadNumberViewTests(TestCase):
    """Tests for the /delivery/loads/next-number/ JSON endpoint."""

    def setUp(self):
        self.user = User.objects.create_user(username="planner2", password="pw")
        self.client.force_login(self.user)

    def test_requires_login(self):
        self.client.logout()
        resp = self.client.get(reverse("next_load_number") + "?year=2026")
        self.assertEqual(resp.status_code, 302)

    def test_returns_1_when_no_loads(self):
        TruckLoad.objects.filter(year=2099).delete()
        resp = self.client.get(reverse("next_load_number") + "?year=2099")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["next_number"], 1)

    def test_returns_next_sequential_number(self):
        TruckLoad.objects.create(year=2088, load_number=1)
        TruckLoad.objects.create(year=2088, load_number=2)
        resp = self.client.get(reverse("next_load_number") + "?year=2088")
        self.assertEqual(resp.json()["next_number"], 3)

    def test_year_rollover_new_year_starts_at_1(self):
        """New year with no loads should return 1 regardless of previous year loads."""
        TruckLoad.objects.create(year=2077, load_number=58)
        resp = self.client.get(reverse("next_load_number") + "?year=2078")
        self.assertEqual(resp.json()["next_number"], 1)

    def test_invalid_year_returns_400(self):
        resp = self.client.get(reverse("next_load_number") + "?year=abc")
        self.assertEqual(resp.status_code, 400)

    def test_defaults_to_current_year_when_no_param(self):
        from django.utils import timezone

        year = timezone.now().year
        TruckLoad.objects.filter(year=year).delete()
        resp = self.client.get(reverse("next_load_number"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["next_number"], 1)

    def test_empty_year_param_falls_back_to_current_year(self):
        """?year= (empty string) should not raise an error."""
        from django.utils import timezone

        year = timezone.now().year
        TruckLoad.objects.filter(year=year).delete()
        resp = self.client.get(reverse("next_load_number") + "?year=")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["next_number"], 1)

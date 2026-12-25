from delivery.services.clamp_decisions import POLICY
from delivery.models import ClampDecision
from delivery.views import _build_review_plan
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse
from inventory.models import (
    ExtraLoadItem,
    Shed,
    ShedOption,
    ShedOptionAssignment,
    TruckLoad,
)
from inventory.services.order_readiness import load_readiness


class ClampDecisionTests(TestCase):
    """Choices stay the planner's. Each is recorded, and flagged when the load changes."""

    def setUp(self):
        self.user = get_user_model().objects.create_user("clamp-planner", is_staff=True)
        self.user.groups.add(Group.objects.get_or_create(name="Management")[0])
        self.client.force_login(self.user)
        self.load = TruckLoad.objects.create(load_number=94, year=2026)
        self.first, self.second, self.third = (
            Shed.objects.create(
                serial=f"CL-{n}",
                style=Shed.Style.A_FRAME,
                width="10",
                length="10",
                roofing_color="CGray",
                status=Shed.Status.ORDERED,
                planner_assigned_deck="lower",
                load=self.load,
            )
            for n in (1, 2, 3)
        )

    def boxes(self):
        *_, plan = _build_review_plan(TruckLoad.objects.get(pk=self.load.pk))
        return {
            box["id"]: box
            for deck in plan["decks"]
            for box in deck["boxes"]
            if box["kind"] == "shed"
        }

    def stale(self):
        return {
            Shed.objects.get(pk=pk).serial
            for pk, box in self.boxes().items()
            if box["clamps_stale"]
        }

    def choose(self, shed, choice, **extra):
        return self.client.post(
            reverse("toggle_item_clamps", args=[self.load.pk, shed.pk]),
            {"clamps": choice, **extra},
        )

    def test_a_choice_is_recorded_with_what_was_suggested(self):
        key = self.boxes()[self.first.pk]["clamp_conditions"]
        response = self.choose(
            self.first,
            "yes",
            conditions=key,
            suggestion="required",
            suggestion_reason="Shingle roof with nothing ahead of it.",
        )
        self.assertEqual(response.json(), {"clamps_required": True})
        decision = ClampDecision.objects.get()
        self.assertEqual(
            (decision.choice, decision.suggestion, decision.created_by, decision.note),
            ("yes", "required", self.user, ""),
        )
        self.assertEqual(decision.conditions, key)
        self.assertEqual(decision.policy_version, POLICY["version"])
        page = self.client.get(reverse("review_load", args=[self.load.pk]))
        self.assertContains(page, "Shingle roof with nothing ahead of it.")

    def test_going_against_required_needs_a_reason(self):
        response = self.choose(self.first, "no", suggestion="required")
        self.assertEqual(response.status_code, 400)
        self.assertIn("reason", response.json()["message"])
        self.assertFalse(ClampDecision.objects.exists())
        self.assertFalse(self.boxes()[self.first.pk]["clamps_reviewed"])
        ok = self.choose(self.first, "no", suggestion="required", note="Tarped <b>")
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(
            self.choose(self.second, "no", suggestion="review").status_code, 200
        )
        page = self.client.get(reverse("review_load", args=[self.load.pk]))
        self.assertContains(page, "Tarped &lt;b&gt;")

    def test_an_outdated_screen_is_refused(self):
        key = self.boxes()[self.second.pk]["clamp_conditions"]
        Shed.objects.filter(pk=self.first.pk).update(width="8")
        self.assertEqual(
            self.choose(self.second, "no", conditions=key).status_code, 409
        )
        self.assertEqual(
            self.choose(self.second, "no", suggestion="maybe").status_code, 400
        )
        self.assertFalse(ClampDecision.objects.exists())

    def test_only_affected_choices_are_flagged(self):
        for shed in (self.first, self.second, self.third):
            self.choose(shed, "yes")
        self.assertEqual(self.stale(), set())
        # The shed and the one behind it are affected. The third is not.
        Shed.objects.filter(pk=self.first.pk).update(NED=True)
        self.assertEqual(self.stale(), {"CL-1", "CL-2"})
        # The choice itself is untouched, and choosing again clears the flag.
        self.assertTrue(self.boxes()[self.first.pk]["clamps_required"])
        self.choose(self.first, "yes")
        self.assertEqual(self.stale(), {"CL-2"})
        self.assertEqual(ClampDecision.objects.filter(shed=self.first).count(), 2)

    def test_what_makes_a_choice_out_of_date(self):
        def height():
            Shed.objects.filter(pk=self.first.pk).update(
                overall_height_override_inches=99
            )

        def roof():
            Shed.objects.filter(pk=self.first.pk).update(roofing_color="custom")

        def option():
            dormer = ShedOption.objects.get_or_create(
                code="SOTD", defaults={"name": "Transom Dormer"}
            )[0]
            ShedOptionAssignment.objects.create(
                shed=self.first, option=dormer, quantity=1
            )

        def order():
            self.client.post(
                reverse("move_load_shed", args=[self.load.pk, self.first.pk]),
                {"deck": "lower", "direction": "aft", "neighbor": self.second.pk},
            )

        def trailer():
            configs = TruckLoad.objects.get(pk=self.load.pk).item_configs
            configs["_trailer"] = {
                "top_length_ft": "10",
                "lower_length_ft": "43",
                "top_height_inches": 60,
                "lower_height_inches": 40,
            }
            TruckLoad.objects.filter(pk=self.load.pk).update(item_configs=configs)

        for change in (height, roof, option, order, trailer):
            with self.subTest(change=change.__name__):
                self.choose(self.first, "yes")
                self.assertNotIn("CL-1", self.stale())
                change()
                self.assertIn("CL-1", self.stale())

    def test_unrelated_changes_and_older_choices_are_not_flagged(self):
        # Chosen before decisions were recorded.
        TruckLoad.objects.filter(pk=self.load.pk).update(
            item_configs={f"shed_{self.first.pk}": {"clamps_required": True}}
        )
        self.assertEqual(self.stale(), set())
        self.choose(self.second, "yes")
        Shed.objects.filter(pk=self.second.pk).update(
            notes="Call first", trim_color="Whi"
        )
        ExtraLoadItem.objects.create(name="Chairs", length=2, width=2, load=self.load)
        self.assertEqual(self.stale(), set())
        # Cleared choices have nothing to recheck.
        self.choose(self.second, "unset")
        Shed.objects.filter(pk=self.second.pk).update(width="12")
        self.assertEqual(self.stale(), set())

    def test_readiness_asks_for_a_recheck(self):
        for shed in (self.first, self.second, self.third):
            self.choose(shed, "yes")
        Shed.objects.filter(pk=self.third.pk).update(width="12")
        *_, plan = _build_review_plan(TruckLoad.objects.get(pk=self.load.pk))
        checks = {check.key: check for check in load_readiness(self.load, plan).checks}
        self.assertIn("Recheck CL-3", checks["clamps"].detail)

    def test_viewers_see_the_recheck_but_not_suggestions(self):
        self.choose(self.first, "yes", suggestion="required", suggestion_reason="Why")
        Shed.objects.filter(pk=self.first.pk).update(width="12")
        self.client.force_login(get_user_model().objects.create_user("viewer"))
        page = self.client.get(reverse("review_load", args=[self.load.pk]))
        self.assertContains(page, "recheck with planner")
        self.assertNotContains(page, "data-clamp-suggestion")
        self.assertEqual(self.choose(self.first, "no").status_code, 403)

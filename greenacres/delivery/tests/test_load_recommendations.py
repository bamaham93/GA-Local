from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from delivery.models import (
    LoadRecommendationBatch,
    LoadRecommendationScoringProfile,
    LoadRule,
)
from delivery.services.load_recommendations import (
    generate_load_recommendations,
    simulate_load_with_shed,
)
from inventory.models import Shed, ShedHeightProfile, TruckLoad


class LoadRecommendationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="planner", password="pw")
        self.load = TruckLoad.objects.create(year=2026, load_number=10)

    def _shed(
        self,
        serial,
        *,
        load=None,
        status=Shed.Status.ORDERED,
        length="10",
        deck=None,
        customer_code="",
        contained_in_shed=None,
        order_date=None,
    ):
        return Shed.objects.create(
            serial=serial,
            width="10",
            length=length,
            style=Shed.Style.CLASSIC,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
            status=status,
            load=load,
            planner_assigned_deck=deck,
            customer_code=customer_code,
            contained_in_shed=contained_in_shed,
            order_date=order_date,
        )

    def test_default_rules_and_profile_are_seeded(self):
        self.assertTrue(LoadRule.objects.filter(slug="lower-deck-capacity").exists())
        profile = LoadRecommendationScoringProfile.get_default()
        self.assertEqual(profile.name, "Balanced Default")
        self.assertTrue(profile.is_default)

    def test_only_load_ready_unassigned_non_contained_sheds_are_considered(self):
        valid = self._shed("VALID001")
        to_order = self._shed("TOORD001", status=Shed.Status.TO_ORDER)
        self._shed("INVENT001", status=Shed.Status.INVENTORY)
        self._shed("WISH001", status=Shed.Status.WISH_LIST)
        self._shed("ASSIGNED001", load=self.load, deck="lower")
        container = self._shed("CONTAINER001")
        self._shed("CONTAINED001", contained_in_shed=container)

        batch = generate_load_recommendations(self.load, user=self.user)
        sheds = {item.shed for item in batch.items.all()}

        self.assertIn(valid, sheds)
        self.assertIn(to_order, sheds)
        self.assertNotIn(container.contained_items.get(), sheds)
        self.assertEqual(len(sheds), 3)

    def test_simulation_does_not_mutate_candidate_assignment(self):
        candidate = self._shed("SIM001")

        simulate_load_with_shed(self.load, candidate, "lower")
        candidate.refresh_from_db()

        self.assertIsNone(candidate.load)
        self.assertIsNone(candidate.planner_assigned_deck)

    def test_hard_failure_is_not_recommended_but_is_snapshotted(self):
        self._shed("TOP001", load=self.load, length="16", deck="top")
        self._shed("LOWER001", load=self.load, length="42", deck="lower")
        candidate = self._shed("BLOCKED001", length="8")

        batch = generate_load_recommendations(self.load, user=self.user)
        item = batch.items.get(shed=candidate)

        self.assertFalse(item.recommended)
        self.assertEqual(item.severity, "hard_fail")
        self.assertEqual(item.suggested_deck, "")
        self.assertTrue(item.validation_snapshot)

    def test_rejected_candidates_are_available_when_profile_toggle_is_enabled(self):
        profile = LoadRecommendationScoringProfile.get_default()
        profile.show_rejected_candidates = True
        profile.save()
        self._shed("TOP002", load=self.load, length="16", deck="top")
        self._shed("LOWER002", load=self.load, length="42", deck="lower")
        self._shed("BLOCKED002", length="8")

        self.client.force_login(self.user)
        response = self.client.get(reverse("review_load", args=[self.load.id]))

        self.assertNotContains(response, "Not Recommended")
        self.assertContains(response, "BLOCKED002")

    def test_scoring_weights_change_recommendation_order(self):
        customer = self._shed("CUST001", customer_code="JACOB")
        stock = self._shed("STOCK001")
        profile = LoadRecommendationScoringProfile.get_default()

        first_batch = generate_load_recommendations(self.load, user=self.user)
        first_items = list(first_batch.items.filter(recommended=True))
        self.assertEqual(first_items[0].shed, customer)

        profile.customer_shed_weight = 0
        profile.gaga_to_order_weight = 2000
        profile.save()
        second_batch = generate_load_recommendations(self.load, user=self.user)
        second_items = list(second_batch.items.filter(recommended=True))

        self.assertEqual(second_items[0].shed, stock)

    def test_order_age_weight_affects_score(self):
        newer = self._shed("NEW001", order_date=date.today())
        older = self._shed("OLD001", order_date=date.today() - timedelta(days=30))
        profile = LoadRecommendationScoringProfile.get_default()
        profile.order_age_weight = 10
        profile.save()

        batch = generate_load_recommendations(self.load, user=self.user)
        items = list(batch.items.filter(recommended=True))

        self.assertEqual(items[0].shed, older)
        self.assertIn(newer, [item.shed for item in items])

    def test_disabled_rule_is_ignored_by_validation_and_recommendations(self):
        LoadRule.objects.filter(slug="lower-deck-capacity").update(enabled=False)
        self._shed("LOWER003", load=self.load, length="42", deck="lower")
        candidate = self._shed("WOULDOVER001", length="8")

        batch = generate_load_recommendations(self.load, user=self.user)
        item = batch.items.get(shed=candidate)

        self.assertTrue(item.recommended)

    def test_overheight_candidate_is_not_recommended(self):
        # A width's own height would win over the all-widths default set here.
        ShedHeightProfile.objects.exclude(width=None).delete()
        ShedHeightProfile.objects.update_or_create(
            style=Shed.Style.CLASSIC,
            width=None,
            defaults={"base_height_ft": Decimal("14.10")},
        )
        candidate = self._shed("TALL001", length="8")

        batch = generate_load_recommendations(self.load, user=self.user)
        item = batch.items.get(shed=candidate)
        snapshot_codes = {entry["code"] for entry in item.validation_snapshot}

        self.assertFalse(item.recommended)
        self.assertEqual(item.severity, "hard_fail")
        self.assertEqual(item.suggested_deck, "")
        self.assertIn("height_constraint", snapshot_codes)
        self.assertTrue(any("14.0 feet" in message for message in item.messages))

    def test_batch_records_scoring_snapshot(self):
        self._shed("SNAP001")

        batch = generate_load_recommendations(self.load, user=self.user)

        self.assertEqual(batch.scoring_snapshot["name"], "Balanced Default")
        self.assertEqual(batch.generated_by, self.user)
        self.assertEqual(LoadRecommendationBatch.objects.count(), 1)

    def test_load_review_renders_recommendations(self):
        self._shed("RENDER001", customer_code="ABC")
        self.client.force_login(self.user)

        response = self.client.get(reverse("review_load", args=[self.load.id]))

        self.assertContains(response, "Unassigned Sheds")
        self.assertContains(response, "Recommended ·")
        self.assertContains(response, "RENDER001")
        self.assertNotContains(response, "Recommended Sheds")
        self.assertNotContains(response, "Score ")
        self.assertIn("unassigned_shed_rows", response.context)

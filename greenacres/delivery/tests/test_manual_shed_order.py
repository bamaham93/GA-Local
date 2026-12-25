import pytest
from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse

from delivery.services.load_visualization import build_load_visualization
from inventory.models import ExtraLoadItem, Shed, TruckLoad


@pytest.mark.fast
class ManualShedOrderTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="planner")
        self.user.groups.add(Group.objects.get_or_create(name="Management")[0])
        self.client.force_login(self.user)
        self.load = TruckLoad.objects.create(year=2026, load_number=1)
        self.review = reverse("review_load", args=[self.load.pk])
        self.first = self.shed("LS264169", "12", style=Shed.Style.MONTEREY, NED=True)
        self.second = self.shed(
            "LS264170", "16", width="8", style=Shed.Style.A_FRAME, NED=True
        )
        self.last = self.shed("LS264171", "10")

    def shed(self, serial, length, deck="lower", **kwargs):
        return Shed.objects.create(
            serial=serial,
            length=length,
            width=kwargs.pop("width", "10"),
            style=kwargs.pop("style", Shed.Style.CLASSIC),
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
            status=Shed.Status.ORDERED,
            load=self.load,
            planner_assigned_deck=deck,
            **kwargs,
        )

    def move(self, shed, direction, neighbor, deck="lower"):
        return self.client.post(
            reverse("move_load_shed", args=[self.load.pk, shed.pk]),
            {"direction": direction, "deck": deck, "neighbor": neighbor.pk},
        )

    def clamps(self, shed, choice):
        return self.client.post(
            reverse("toggle_item_clamps", args=[self.load.pk, shed.pk]),
            {"clamps": choice},
        )

    def test_hitch_order_matches_diagram_and_keeps_clamps_with_serial(self):
        self.assertTrue(self.clamps(self.first, "yes").json()["clamps_required"])
        self.assertEqual(self.move(self.second, "forward", self.first).status_code, 200)
        self.assertTrue(self.clamps(self.second, "yes").json()["clamps_required"])
        response = self.client.get(self.review)
        expected = [self.second, self.first, self.last]
        self.assertEqual(response.context["lower_deck"], expected)
        deck = response.context["load_visualization"]["decks"][1]
        self.assertEqual(
            [box["label"] for box in deck["boxes"]], [s.serial for s in expected]
        )
        self.assertEqual([box["clamp_inches"] for box in deck["boxes"]], [6, 6, 0])
        self.assertAlmostEqual(deck["used"] * 12, 42 * 12 + 10)
        self.assertFalse(deck["boxes"][2]["clamps_reviewed"])
        self.assertContains(response, "delivery/load_visualization.js", count=1)
        self.assertContains(response, 'data-direction="forward"', count=3)
        self.assertEqual(self.move(self.second, "aft", self.first).status_code, 200)
        self.assertEqual(
            self.client.get(self.review).context["lower_deck"],
            [self.first, self.second, self.last],
        )

    def test_rejects_stale_neighbor_boundaries_and_non_members(self):
        top = self.shed("TOP", "8", deck="top")
        nested = self.shed("KIT", "8", contained_in_shed=self.first)
        for shed, direction, neighbor in [
            (self.first, "forward", self.last),
            (self.last, "aft", self.first),
            (self.first, "aft", self.last),
            (top, "aft", self.first),
            (nested, "forward", self.first),
        ]:
            self.assertEqual(self.move(shed, direction, neighbor).status_code, 409)
        self.assertEqual(
            self.move(self.first, "sideways", self.second).status_code, 400
        )
        self.assertEqual(
            self.move(self.first, "aft", self.second, "other").status_code, 400
        )
        other = TruckLoad.objects.create(year=2026, load_number=2)
        Shed.objects.filter(pk=self.second.pk).update(load=other)
        self.assertEqual(self.move(self.second, "forward", self.first).status_code, 409)
        self.load.refresh_from_db()
        self.assertEqual(self.load.item_configs, {})

    def test_decks_and_defaults_survive_membership_changes(self):
        a = self.shed("A", "8", deck="top")
        b = self.shed("B", "8", deck="top")
        self.assertEqual(self.move(b, "forward", a, "top").status_code, 200)
        self.assertEqual(self.move(self.second, "forward", self.first).status_code, 200)
        defaults = {
            "clamp_length_inches": 4,
            "ned_eaves_per_side_inches": 5,
            "margin_between_sheds_inches": 7,
        }
        self.client.post(
            reverse("update_load_visualization_defaults", args=[self.load.pk]), defaults
        )
        Shed.objects.filter(pk=self.first.pk).update(load=None)
        new = self.shed("NEW", "8")
        response = self.client.get(self.review)
        self.assertEqual(response.context["lower_deck"], [self.second, self.last, new])
        self.assertEqual(response.context["top_deck"], [b, a])
        self.assertEqual(
            response.context["visualization_defaults"],
            {**defaults, "signature_eaves_per_side_inches": None},
        )

    def test_clamps_are_explicit_and_do_not_apply_to_same_id_extra_items(self):
        for choice, expected in [
            ("yes", True),
            ("yes", True),
            ("no", False),
            ("unset", None),
        ]:
            self.assertIs(
                self.clamps(self.first, choice).json()["clamps_required"], expected
            )
        self.assertEqual(self.clamps(self.first, "invalid").status_code, 400)
        self.clamps(self.first, "yes")
        self.load.refresh_from_db()
        extra = ExtraLoadItem(pk=self.first.pk, length=8, name="Crate")
        result = build_load_visualization([], [extra], [], self.load.item_configs)
        self.assertEqual(result["decks"][1]["boxes"][0]["clamp_inches"], 0)

    def test_management_only_post_and_read_only_driver_summary(self):
        url = reverse("move_load_shed", args=[self.load.pk, self.first.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.clamps(self.first, "yes")
        self.clamps(self.second, "no")
        self.user.groups.clear()
        self.assertEqual(self.move(self.second, "forward", self.first).status_code, 403)
        self.assertEqual(self.clamps(self.first, "no").status_code, 403)
        response = self.client.get(self.review)
        self.assertNotContains(response, 'data-direction="forward"')
        self.assertContains(response, "Clamps required")
        self.assertContains(response, "No clamps")
        self.assertContains(response, "Confirm clamps with planner")

    def test_partial_refresh_skips_recommendation_writes(self):
        from delivery.models import LoadRecommendationBatch

        response = self.client.get(self.review, {"panel": "visualization"})
        self.assertContains(response, 'id="load-plan"', count=1)
        self.assertNotContains(response, 'id="unassigned"')
        self.assertFalse(
            LoadRecommendationBatch.objects.filter(load=self.load).exists()
        )

    def test_autosave_feedback_and_allowances(self):
        url = reverse("update_load_visualization_defaults", args=[self.load.pk])
        headers = {"accept": "application/json"}
        self.assertEqual(self.client.post(url, {}, headers=headers).status_code, 400)
        values = {
            "clamp_length_inches": 6,
            "ned_eaves_per_side_inches": 7,
            "margin_between_sheds_inches": 8,
        }
        self.assertEqual(
            self.client.post(url, values, headers=headers).status_code, 200
        )
        self.clamps(self.first, "yes")
        self.clamps(self.second, "yes")
        height = reverse("update_shed_height_override", args=[self.first.pk])
        self.assertEqual(
            self.client.post(height, {"height_feet": 31}, headers=headers).status_code,
            400,
        )
        self.client.post(
            height, {"height_feet": 12, "height_inches": 2}, headers=headers
        )
        response = self.client.get(self.review)
        self.assertContains(response, "4 in over")
        self.assertEqual(
            response.context["load_visualization"]["highest_point"]["height_inches"],
            180,
        )
        self.assertTrue(response.context["lower_over_capacity"])
        self.assertContains(response, 'id="height-settings-modal"', count=1)
        self.assertContains(response, 'id="shed-height-override-modal"', count=1)

    def test_trailer_dimensions_are_snapshotted_per_load(self):
        from delivery.services.load_recommendations import _configured_deck_length
        from decimal import Decimal

        url = reverse("set_load_trailer", args=[self.load.pk])
        values = {
            "action": "save",
            "name": "Short step",
            "top_length_ft": "12.50",
            "lower_length_ft": "40",
            "top_height_inches": 60,
            "lower_height_inches": 42,
        }
        self.move(self.second, "forward", self.first)
        self.clamps(self.second, "yes")
        profile = self.client.post(url, values).json()["trailer"]
        response = self.client.get(self.review)
        self.assertEqual(response.context["trailer_length"], Decimal("52.50"))
        self.assertEqual(response.context["lower_deck"][0], self.second)
        diagram = response.context["load_visualization"]
        self.assertEqual([d["length"] for d in diagram["decks"]], [12.5, 40])
        self.assertEqual([d["height_inches"] for d in diagram["decks"]], [60, 42])
        self.assertTrue(response.context["lower_over_capacity"])
        self.assertEqual(diagram["decks"][1]["boxes"][0]["clamp_inches"], 6)
        self.load.refresh_from_db()
        self.assertEqual(_configured_deck_length("lower", self.load), 40)
        second_load = TruckLoad.objects.create(year=2026, load_number=2)
        other_url = reverse("set_load_trailer", args=[second_load.pk])
        select = {"action": "select", "profile_id": profile["id"]}
        self.assertEqual(self.client.post(other_url, select).status_code, 200)
        changed = {**values, "profile_id": profile["id"], "lower_length_ft": "45"}
        self.assertEqual(self.client.post(url, changed).status_code, 200)
        second_load.refresh_from_db()
        self.assertEqual(second_load.item_configs["_trailer"], profile)
        self.client.post(url, {"action": "select", "profile_id": ""})
        self.load.refresh_from_db()
        self.assertNotIn("_trailer", self.load.item_configs)
        self.assertTrue(
            self.load.item_configs[f"shed_{self.second.pk}"]["clamps_required"]
        )

    def test_trailer_validation_and_permissions(self):
        url = reverse("set_load_trailer", args=[self.load.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        data = {
            "action": "save",
            "name": "Step",
            "top_length_ft": 10,
            "lower_length_ft": 43,
            "top_height_inches": 54,
            "lower_height_inches": 34,
        }
        for key in ("top_length_ft", "lower_height_inches"):
            self.assertEqual(self.client.post(url, {**data, key: 0}).status_code, 400)
        self.assertEqual(self.client.post(url, data).status_code, 200)
        self.assertEqual(
            self.client.post(url, {**data, "name": "step"}).status_code, 400
        )
        self.user.groups.clear()
        self.assertEqual(self.client.post(url, data).status_code, 403)
        self.assertNotContains(self.client.get(self.review), 'id="load-trailer"')

    def test_shade_assignment_does_not_move_a_shed_with_same_pk(self):
        from inventory.models import ShadeStructure

        shade = ShadeStructure.objects.create(
            pk=self.first.pk,
            serial="CL123",
            width="8",
            length="8",
            structure_style="PAV",
            shape="RECT",
            load=self.load,
        )
        url = reverse("reassign_shed", args=[shade.pk, "unassigned"])
        self.assertEqual(
            self.client.post(
                url, {"kind": "shade", "load_id": self.load.pk}
            ).status_code,
            200,
        )
        self.first.refresh_from_db()
        shade.refresh_from_db()
        self.assertIsNone(shade.load_id)
        self.assertEqual(self.first.load_id, self.load.pk)

    def test_signature_eaves_take_no_room_until_measured(self):
        self.clamps(self.last, "yes")

        def box():
            plan = self.client.get(self.review).context["load_visualization"]
            return plan["decks"][1]["boxes"][2]

        before = box()
        self.assertTrue(before["is_signature"])
        self.assertFalse(before["eaves_known"])
        self.assertEqual(before["eaves_inches"], 0)
        url = reverse("update_load_visualization_defaults", args=[self.load.pk])
        values = {
            "clamp_length_inches": 6,
            "ned_eaves_per_side_inches": 7,
            "margin_between_sheds_inches": 6,
        }
        blank = {**values, "signature_eaves_per_side_inches": ""}
        self.client.post(url, blank)
        self.assertFalse(box()["eaves_known"])
        self.load.refresh_from_db()
        self.assertEqual(self.load.item_configs["_defaults"], values)
        self.client.post(url, {**values, "signature_eaves_per_side_inches": "3"})
        after = box()
        self.assertTrue(after["eaves_known"])
        self.assertEqual(after["eaves_inches"], 6)
        self.assertAlmostEqual(after["loaded_length"], before["loaded_length"] + 0.5)
        self.assertContains(
            self.client.get(self.review), 'name="signature_eaves_per_side_inches"'
        )
        # Zero is a measurement too.
        self.client.post(url, {**values, "signature_eaves_per_side_inches": "0"})
        self.assertTrue(box()["eaves_known"])
        self.client.post(url, {**values, "signature_eaves_per_side_inches": "121"})
        self.assertEqual(box()["eaves_inches"], 0)

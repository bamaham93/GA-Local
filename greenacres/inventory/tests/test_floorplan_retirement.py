"""Replace the legacy Floorplan Editor with the 3D Designer (issue #616)."""

import copy
import json
from io import StringIO
from uuid import uuid4

from django.contrib.auth.models import Group, User
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from inventory.designer_import import shed_preview
from inventory.models import DesignerCreation, FloorplanPlacement, Shed, ShedOption
from notifications.models import Notification
from stores.models import Store

from .test_designer_update import CONFIG


def _option(name, locatable=True):
    option = ShedOption.objects.create(name=name)
    option.is_locatable = locatable
    option.floorplan_width_ft = 3
    option.save()
    return option


class FloorplanRetirementTests(TestCase):
    def setUp(self):
        self.store = Store.objects.create(name="Floorplan Test", code="floorplan-test")
        self.group = Group.objects.create(name="Store: Floorplan Test")
        self.user = User.objects.create_user(username="floorplan-616")
        self.user.groups.add(self.group)
        self.client.force_login(self.user)
        self.window = _option("18x27 Window")
        self.shutters = ShedOption.objects.create(name="Shutters")
        self.ramp = _option("Floorplan Test Ramp")
        self.arched = _option("Arched Door")  # locatable, no 3D model
        self.box = _option("Window Box")  # decorative, never placed
        self.config = copy.deepcopy(CONFIG)

    # -- helpers ---------------------------------------------------------
    def create(self, stage=Shed.Status.TO_ORDER):
        response = self.client.post(
            reverse("designer_create"),
            {
                "stage": Shed.Status.TO_ORDER,
                "request_id": str(uuid4()),
                "configuration": self.config,
            },
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 201, response.content)
        shed = Shed.objects.get(pk=response.json()["shed_id"])
        Shed.objects.filter(pk=shed.pk).update(status=stage, notes="Keep note")
        shed.refresh_from_db()
        self.ramp_link = shed.option_links.create(option=self.ramp, quantity=2)
        self.arched_link = shed.option_links.create(option=self.arched, quantity=1)
        shed.option_links.create(option=self.box, quantity=1)
        # Ramp #1 saved by the legacy editor on its left wall (Designer front).
        FloorplanPlacement.objects.create(
            shed=shed,
            option_assignment=self.ramp_link,
            placement_index=1,
            pos_x=0,
            pos_y=5,
            wall="left",
        )
        return shed

    def binding(self, shed):
        response = self.client.get(reverse("designer_open", args=[shed.pk]))
        self.assertEqual(response.status_code, 200)
        return response.context["designer_source"]

    def post(self, name, shed, token, configuration=None, items=None):
        body = {"source_token": token, "configuration": configuration or self.config}
        if items is not None:
            body["floorplan_items"] = items
        return self.client.post(
            reverse(name, args=[shed.pk]), body, content_type="application/json"
        )

    def placement(self, link, index):
        return FloorplanPlacement.objects.get(
            option_assignment=link, placement_index=index
        )

    def reminders(self, link):
        return Notification.objects.filter(
            dismissed=False, category=f"floorplan_unplaced_{link.pk}"
        )

    # -- routes and edit page --------------------------------------------
    def test_old_floorplan_bookmark_opens_the_designer(self):
        shed = self.create()
        response = self.client.get(f"/inventory/sheds/{shed.pk}/floorplan/")
        self.assertRedirects(
            response,
            reverse("designer_open", args=[shed.pk]),
            fetch_redirect_response=False,
        )

    @override_settings(FLOORPLAN_LEGACY_EDITOR=True)
    def test_rollback_setting_restores_the_legacy_editor(self):
        shed = self.create()
        response = self.client.get(f"/inventory/sheds/{shed.pk}/floorplan/")
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "inventory/floorplan_editor.html")

    def test_legacy_editor_stays_available_for_rollback(self):
        shed = self.create()
        response = self.client.get(reverse("floorplan_editor_legacy", args=[shed.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "data-legacy-floorplan")
        self.assertContains(response, reverse("floorplan_save", args=[shed.pk]))

    def test_shed_that_cannot_open_in_3d_falls_back_to_legacy_editor(self):
        shed = Shed.objects.create(
            serial="FP616X", width="12", length="120", style="M", status="inv"
        )
        response = self.client.get(f"/inventory/sheds/{shed.pk}/floorplan/")
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "inventory/floorplan_editor.html")

    def test_edit_page_has_one_layout_control(self):
        shed = self.create()
        response = self.client.get(reverse("edit_shed", args=[shed.pk]))
        self.assertNotContains(response, "Open Floorplan Editor")
        self.assertContains(response, 'id="openIn3D"')

    # -- floorplan items in the Designer ---------------------------------
    def test_designer_lists_items_without_a_3d_model(self):
        shed = self.create()
        items = self.binding(shed)["floorplan_items"]
        names = [(i["name"], i["index"]) for i in items]
        self.assertEqual(
            names,
            [
                ("Arched Door", 1),
                ("Floorplan Test Ramp", 1),
                ("Floorplan Test Ramp", 2),
            ],
        )
        ramp = items[1]
        # Legacy left wall at y=5 on a 20 ft shed: Designer front, 15 ft from its left corner.
        self.assertEqual(ramp["placement"], {"wall": "front", "along": 15.0})
        self.assertIsNone(items[2]["placement"])
        self.assertTrue(items[0]["wall_only"])

    def test_update_saves_item_positions_and_keeps_reminders_in_step(self):
        shed = self.create()
        token = self.binding(shed)["token"]
        items = [
            {
                "assignment_id": self.ramp_link.pk,
                "index": 1,
                "wall": "back",
                "along": 4,
            },
            {
                "assignment_id": self.ramp_link.pk,
                "index": 2,
                "wall": "interior",
                "from_left": 3,
                "from_front": 2,
            },
            {
                "assignment_id": self.arched_link.pk,
                "index": 1,
                "wall": "left",
                "along": 6,
            },
        ]

        response = self.post("designer_update", shed, token, items=items)

        self.assertEqual(response.status_code, 200, response.content)
        first = self.placement(self.ramp_link, 1)
        self.assertEqual((first.wall, first.pos_x, first.pos_y), ("right", 12, 4))
        second = self.placement(self.ramp_link, 2)
        self.assertEqual((second.wall, second.pos_x, second.pos_y), ("interior", 2, 3))
        arched = self.placement(self.arched_link, 1)
        self.assertEqual((arched.wall, arched.pos_x, arched.pos_y), ("front", 6, 0))
        self.assertFalse(self.reminders(self.ramp_link).exists())
        # Designer windows are still placed from the 3D walls.
        self.assertEqual(
            FloorplanPlacement.objects.filter(
                option_assignment__option=self.window
            ).count(),
            2,
        )

    def test_partial_layout_creates_an_unplaced_reminder(self):
        shed = self.create()
        token = self.binding(shed)["token"]
        items = [
            {"assignment_id": self.ramp_link.pk, "index": 1, "wall": ""},
            {
                "assignment_id": self.ramp_link.pk,
                "index": 2,
                "wall": "front",
                "along": 2,
            },
        ]

        response = self.post("designer_update", shed, token, items=items)

        self.assertEqual(response.status_code, 200, response.content)
        self.assertFalse(
            FloorplanPlacement.objects.filter(
                option_assignment=self.ramp_link, placement_index=1
            ).exists()
        )
        self.assertTrue(self.reminders(self.ramp_link).exists())
        self.assertTrue(self.reminders(self.arched_link).exists())

    def test_items_left_out_keep_their_saved_position(self):
        shed = self.create()
        token = self.binding(shed)["token"]
        response = self.post("designer_update", shed, token, items=[])
        self.assertEqual(response.status_code, 200, response.content)
        first = self.placement(self.ramp_link, 1)
        self.assertEqual((first.wall, first.pos_x, first.pos_y), ("left", 0, 5))

    def test_doors_cannot_be_placed_in_the_interior(self):
        shed = self.create()
        token = self.binding(shed)["token"]
        items = [
            {
                "assignment_id": self.arched_link.pk,
                "index": 1,
                "wall": "interior",
                "from_left": 3,
                "from_front": 2,
            }
        ]
        response = self.post("designer_update", shed, token, items=items)
        self.assertEqual(response.status_code, 422)
        self.assertIn("wall", response.json()["error"])
        self.assertFalse(
            FloorplanPlacement.objects.filter(
                option_assignment=self.arched_link
            ).exists()
        )

    def test_item_outside_its_wall_is_refused(self):
        shed = self.create()
        token = self.binding(shed)["token"]
        items = [
            {
                "assignment_id": self.ramp_link.pk,
                "index": 1,
                "wall": "left",
                "along": 13,
            }
        ]
        response = self.post("designer_update", shed, token, items=items)
        self.assertEqual(response.status_code, 422)

    # -- layout-only corrections on later-stage sheds ---------------------
    def test_ordered_shed_offers_layout_not_update(self):
        shed = self.create(Shed.Status.ORDERED)
        binding = self.binding(shed)
        self.assertFalse(binding["can_update"])
        self.assertTrue(binding["can_layout"])
        self.assertEqual(
            binding["layout_url"], reverse("designer_layout", args=[shed.pk])
        )

    def test_layout_correction_moves_openings_and_items_only(self):
        shed = self.create(Shed.Status.ORDERED)
        before = Shed.objects.filter(pk=shed.pk).values().get()
        options_before = list(
            shed.option_links.order_by("pk").values_list("option_id", "quantity")
        )
        token = self.binding(shed)["token"]
        self.config["walls"]["front"] = [
            {"type": "win18x27", "x": -2, "shutters": True},
            {"type": "win18x27", "x": 6, "shutters": False},
        ]
        items = [
            {
                "assignment_id": self.ramp_link.pk,
                "index": 2,
                "wall": "right",
                "along": 3,
            }
        ]

        response = self.post("designer_layout", shed, token, items=items)

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(Shed.objects.filter(pk=shed.pk).values().get(), before)
        self.assertEqual(
            list(shed.option_links.order_by("pk").values_list("option_id", "quantity")),
            options_before,
        )
        windows = FloorplanPlacement.objects.filter(
            option_assignment__option=self.window
        ).order_by("placement_index")
        # Designer front is legacy left (x = 0); offset -2 on a 20 ft wall is y = 12.
        self.assertEqual(
            [(p.wall, p.pos_x, p.pos_y) for p in windows],
            [("left", 0, 12), ("left", 0, 4)],
        )
        second = self.placement(self.ramp_link, 2)
        self.assertEqual((second.wall, second.pos_x, second.pos_y), ("back", 9, 20))
        saved = DesignerCreation.objects.get(shed=shed).configuration
        self.assertEqual(saved["walls"]["front"][0]["x"], -2)
        self.assertEqual(
            response.json()["floorplan_items"][2]["placement"]["wall"], "right"
        )

        # The returned token is current, so a second correction in the same tab works.
        again = self.post(
            "designer_layout", shed, response.json()["source_token"], items=[]
        )
        self.assertEqual(again.status_code, 200, again.content)

    def test_layout_only_uses_ebms_identity_and_preserves_existing_vent_quantity(self):
        self.window.name = "Renamed window product"
        self.window.code = "SOW1827"
        self.window.save()
        vent = ShedOption.objects.create(name="Renamed deluxe vent", code="SODGV")
        self.config["vents"] = {"gable": "deluxe"}
        shed = self.create(Shed.Status.ORDERED)
        link = shed.option_links.get(option=vent)
        self.assertEqual(link.quantity, 2)
        # A legacy record may contain only one vent. Layout edits must not reprice it.
        shed.option_links.filter(pk=link.pk).update(quantity=1)
        token = self.binding(shed)["token"]
        self.config["walls"]["front"][0]["x"] = -3
        response = self.post("designer_layout", shed, token)
        self.assertEqual(response.status_code, 200, response.content)
        link.refresh_from_db()
        self.assertEqual(link.quantity, 1)
        self.assertEqual(shed.option_links.get(option=self.window).quantity, 2)

    def test_layout_correction_refuses_option_changes(self):
        shed = self.create(Shed.Status.INVENTORY)
        token = self.binding(shed)["token"]
        self.config["walls"]["back"] = [{"type": "win18x27", "x": 0}]
        response = self.post("designer_layout", shed, token)
        self.assertEqual(response.status_code, 422)
        self.assertIn("18 × 27 window", response.json()["error"])
        self.assertIn("copy", response.json()["error"])

    def test_layout_save_accepts_custom_colors_and_included_deluxe_trim(self):
        self.config["trimLevel"] = "newengland"
        self.config["colors"].update(siding="#123456", roof="#654321")
        self.config["walls"]["front"][0]["windowTrim"] = True
        shed = self.create(stage=Shed.Status.ORDERED)
        # Older Deluxe orders still list the trim that is now included.
        trim = ShedOption.objects.create(name="NED Trim", code="SONEDWT")
        link = shed.option_links.create(option=trim, quantity=1)
        token = self.binding(shed)["token"]
        self.config["walls"]["front"][0]["x"] = -5
        response = self.post("designer_layout", shed, token)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(shed.option_links.filter(pk=link.pk).exists())

    def test_layout_save_accepts_included_signature_trim_with_old_miratec_row(self):
        self.config["walls"]["front"][0]["windowTrim"] = True
        shed = self.create(stage=Shed.Status.ORDERED)
        # Older Signature orders list Miratec for the trim that is included.
        trim = ShedOption.objects.create(name="Miratec Trim", code="SPOWT")
        link = shed.option_links.create(option=trim, quantity=1)
        token = self.binding(shed)["token"]
        self.config["walls"]["front"][0]["x"] = -5
        response = self.post("designer_layout", shed, token)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(shed.option_links.filter(pk=link.pk).exists())

    def test_layout_correction_refuses_adding_mini_barn_trim(self):
        ShedOption.objects.create(name="Miratec Trim", code="SPOWT")
        self.config["style"] = "mini-barn"
        self.config["walls"]["front"] = []
        self.config["walls"]["right"] = [{"type": "win18x27", "x": 0}]
        shed = self.create(Shed.Status.ORDERED)
        token = self.binding(shed)["token"]
        self.config["walls"]["right"][0]["windowTrim"] = True
        response = self.post("designer_layout", shed, token)
        self.assertEqual(response.status_code, 422)
        self.assertIn("windowTrim", response.json()["error"])

    def test_layout_correction_refuses_shutter_changes(self):
        shed = self.create(Shed.Status.SOLD)
        token = self.binding(shed)["token"]
        self.config["walls"]["front"][1]["shutters"] = True
        response = self.post("designer_layout", shed, token)
        self.assertEqual(response.status_code, 422)
        self.assertIn("shutters", response.json()["error"])

    def test_layout_correction_refuses_design_changes(self):
        shed = self.create(Shed.Status.ORDERED)
        token = self.binding(shed)["token"]
        self.config["colors"]["siding"] = "paint:LGray"
        response = self.post("designer_layout", shed, token)
        self.assertEqual(response.status_code, 422)
        self.assertIn("colors", response.json()["error"])
        self.config = copy.deepcopy(CONFIG)
        self.config["width"] = 10
        response = self.post("designer_layout", shed, token)
        self.assertEqual(response.status_code, 422)
        self.assertIn("size", response.json()["error"])

    def test_layout_correction_allows_an_unplaced_window(self):
        shed = self.create(Shed.Status.ORDERED)
        token = self.binding(shed)["token"]
        window = self.config["walls"]["front"].pop(1)
        self.config["unplaced"] = [
            {"name": "18x27 Window", "index": 2, "opening": window}
        ]
        response = self.post("designer_layout", shed, token)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(
            FloorplanPlacement.objects.filter(
                option_assignment__option=self.window
            ).count(),
            1,
        )
        window_link = shed.option_links.get(option=self.window)
        self.assertTrue(self.reminders(window_link).exists())

    def test_layout_correction_detects_a_stale_tab(self):
        shed = self.create(Shed.Status.ORDERED)
        token = self.binding(shed)["token"]
        Shed.objects.filter(pk=shed.pk).update(notes="A colleague's note")
        response = self.post("designer_layout", shed, token)
        self.assertEqual(response.status_code, 409)
        self.assertTrue(response.json()["stale"])

    def test_layout_correction_needs_the_launch_and_store_access(self):
        shed = self.create(Shed.Status.ORDERED)
        token = self.binding(shed)["token"]
        # A shared link carries no token.
        self.assertEqual(self.post("designer_layout", shed, "").status_code, 403)
        outsider = User.objects.create_user(username="no-store-616")
        self.client.force_login(outsider)
        # Someone else's token is refused, and without store access there is none to get.
        self.assertEqual(self.post("designer_layout", shed, token).status_code, 403)
        response = self.client.get(reverse("designer_open", args=[shed.pk]))
        self.assertIn(response.status_code, (403, 200))
        if response.status_code == 200:
            self.assertIsNone(response.context["designer_source"])

    def test_layout_route_refuses_sheds_that_can_be_updated(self):
        shed = self.create(Shed.Status.TO_ORDER)
        token = self.binding(shed)["token"]
        self.assertEqual(self.post("designer_layout", shed, token).status_code, 409)

    def test_layout_correction_on_a_shed_imported_from_legacy_placements(self):
        shed = Shed.objects.create(
            serial="FP616L",
            width="10",
            length="16",
            style=Shed.Style.A_FRAME,
            siding_painted=True,
            siding_color="IrOre",
            trim_color="LGray",
            roofing_color="CGray",
            status=Shed.Status.INVENTORY,
            store=self.store,
        )
        link = shed.option_links.create(option=self.window, quantity=1)
        FloorplanPlacement.objects.create(
            shed=shed,
            option_assignment=link,
            placement_index=1,
            pos_x=0,
            pos_y=8,
            wall="left",
        )
        binding = self.binding(shed)
        config = shed_preview(shed)["configuration"]
        config["walls"]["front"][0]["x"] = 3
        response = self.post(
            "designer_layout", shed, binding["token"], configuration=config
        )
        self.assertEqual(response.status_code, 200, response.content)
        moved = self.placement(link, 1)
        self.assertEqual((moved.wall, moved.pos_x, moved.pos_y), ("left", 0, 5))
        self.assertFalse(DesignerCreation.objects.filter(shed=shed).exists())

    def test_legacy_layout_retains_explicit_tight_fit_review(self):
        shed = self.create(stage=Shed.Status.INVENTORY)
        DesignerCreation.objects.filter(shed=shed).delete()
        self.config["tightFitWalls"] = ["front"]
        response = self.post("designer_layout", shed, self.binding(shed)["token"])
        self.assertEqual(response.status_code, 200, response.content)
        saved = DesignerCreation.objects.get(shed=shed)
        self.assertEqual(saved.configuration["tightFitWalls"], ["front"])
        reopened = self.client.get(reverse("designer_open", args=[shed.pk]))
        self.assertEqual(
            reopened.context["designer_saved_state"]["tightFitWalls"], ["front"]
        )

    # -- deployed-data check ---------------------------------------------
    def test_retirement_check_reports_placements(self):
        shed = self.create(Shed.Status.ORDERED)
        FloorplanPlacement.objects.create(
            shed=shed,
            option_assignment=self.arched_link,
            placement_index=1,
            pos_x=4,
            pos_y=4,
            wall="front",  # not on the front edge: unreadable
        )
        out = StringIO()
        with self.assertRaises(SystemExit):
            call_command("check_floorplan_retirement", stdout=out)
        report = out.getvalue()
        self.assertIn("Floorplan Test Ramp", report)
        self.assertIn(
            "Item placements the items list cannot show (kept as saved): 1", report
        )
        self.assertIn("Arched Door #1", report)

    def test_retirement_check_passes_clean_data(self):
        self.create(Shed.Status.ORDERED)
        out = StringIO()
        call_command("check_floorplan_retirement", stdout=out)
        self.assertIn("No placement needs review.", out.getvalue())
        json.dumps(out.getvalue())

    def test_layout_save_refreshes_signature_and_reopens_saved_positions(self):
        from inventory.designer_import import inventory_signature

        for stage in (Shed.Status.ORDERED, Shed.Status.INVENTORY, Shed.Status.SOLD):
            with self.subTest(stage=stage):
                shed = self.create(stage)
                before = Shed.objects.filter(pk=shed.pk).values().get()
                before_options = list(shed.option_links.order_by("pk").values())
                config = copy.deepcopy(self.config)
                config["walls"]["front"][0]["x"] = -3
                token = self.binding(shed)["token"]
                response = self.post(
                    "designer_layout", shed, token, configuration=config, items=[]
                )
                self.assertEqual(response.status_code, 200, response.content)
                self.assertEqual(Shed.objects.filter(pk=shed.pk).values().get(), before)
                self.assertEqual(
                    list(shed.option_links.order_by("pk").values()), before_options
                )
                saved = DesignerCreation.objects.get(shed=shed)
                self.assertEqual(
                    saved.inventory_signature,
                    inventory_signature(shed, shed_preview(shed)),
                )
                reopened = self.client.get(reverse("designer_open", args=[shed.pk]))
                self.assertIsNone(reopened.context["designer_import"])
                self.assertEqual(
                    reopened.context["designer_saved_state"]["walls"], config["walls"]
                )
                self.assertTrue(reopened.context["designer_source"]["can_layout"])
                kept = self.placement(self.ramp_link, 1)
                self.assertEqual((kept.wall, kept.pos_x, kept.pos_y), ("left", 0, 5))

    def test_saved_shed_with_invalid_current_dimensions_uses_legacy_fallback(self):
        shed = self.create(Shed.Status.ORDERED)
        Shed.objects.filter(pk=shed.pk).update(length="120")
        response = self.client.get(reverse("floorplan_editor", args=[shed.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "inventory/floorplan_editor.html")

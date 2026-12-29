"""Update a Designer source shed in place, or save a copy (issue #615)."""

import copy
import json
from uuid import uuid4

from django.contrib.auth.models import Group, User
from django.core import mail, signing
from django.test import TestCase
from django.urls import reverse
from inventory.designer_update import SOURCE_SALT
from inventory.models import (
    DesignerCreation,
    FloorplanPlacement,
    Shed,
    ShedOption,
    TruckLoad,
)
from stores.models import Store

CONFIG = {
    "style": "a-frame",
    "width": 12,
    "length": 20,
    "siding": "panel",
    "roof": "shingles",
    "trimLevel": "signature",
    "colors": {
        "siding": "paint:IrOre",
        "trim": "paint:LGray",
        "roof": "roof:CGray",
        "door": "match",
        "shutter": "paint:Black",
    },
    "walls": {
        "front": [
            {"type": "win18x27", "x": -4, "shutters": True},
            {"type": "win18x27", "x": 4, "shutters": False},
        ],
        "back": [],
        "left": [],
        "right": [],
    },
}


class DesignerUpdateTests(TestCase):
    def setUp(self):
        self.store = Store.objects.create(name="Designer Test", code="designer-test")
        self.group = Group.objects.create(name="Store: Designer Test")
        self.user = self.make_user("designer-update")
        self.client.force_login(self.user)
        self.window = ShedOption.objects.create(name="18x27 Window", is_locatable=True)
        self.shutters = ShedOption.objects.create(name="Shutters")
        self.unmapped = ShedOption.objects.create(name="Designer Test Ramp")
        self.config = copy.deepcopy(CONFIG)

    def make_user(self, username):
        user = User.objects.create_user(username=username)
        user.groups.add(self.group)
        return user

    def create_source(self, stage=Shed.Status.TO_ORDER):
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
        load = TruckLoad.objects.create(
            year=2026, load_number=600 + TruckLoad.objects.count()
        )
        Shed.objects.filter(pk=shed.pk).update(
            status=stage,
            customer_code="CUST615",
            notes="Call before delivery",
            load=load,
        )
        shed.refresh_from_db()
        shed.option_links.create(option=self.unmapped, quantity=1, note="Keep me")
        return shed

    def open(self, shed):
        response = self.client.get(reverse("designer_open", args=[shed.pk]))
        self.assertEqual(response.status_code, 200)
        return response

    def token(self, shed):
        return self.open(shed).context["designer_source"]["token"]

    def update(self, shed, token, configuration=None):
        return self.client.post(
            reverse("designer_update", args=[shed.pk]),
            {
                "source_token": token,
                "configuration": configuration or self.config,
            },
            content_type="application/json",
        )

    def test_update_to_order_shed_keeps_identity_stage_and_unrelated_data(self):
        shed = self.create_source()
        before = Shed.objects.get(pk=shed.pk)
        token = self.token(shed)
        self.config["width"] = 10
        self.config["length"] = 16
        self.config["colors"]["siding"] = "paint:LGray"
        self.config["walls"]["front"] = [{"type": "win18x27", "x": 0}]

        response = self.update(shed, token)

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["shed_id"], shed.pk)
        self.assertEqual(Shed.objects.count(), 1)
        shed.refresh_from_db()
        self.assertEqual((shed.width, shed.length), ("10", "16"))
        self.assertEqual(shed.siding_color, "LGray")
        for field in ("pk", "status", "store_id", "customer_code", "serial", "load_id"):
            self.assertEqual(getattr(shed, field), getattr(before, field), field)
        self.assertEqual(shed.notes, "Call before delivery")
        windows = shed.option_links.get(option=self.window)
        self.assertEqual(windows.quantity, 1)
        self.assertEqual(
            FloorplanPlacement.objects.filter(option_assignment=windows).count(), 1
        )
        self.assertFalse(shed.option_links.filter(option=self.shutters).exists())
        kept = shed.option_links.get(option=self.unmapped)
        self.assertEqual((kept.quantity, kept.note), (1, "Keep me"))
        self.assertEqual(
            DesignerCreation.objects.get(shed=shed).configuration, self.config
        )
        self.assertEqual(len(mail.outbox), 0)

    def test_copy_to_wishlist_leaves_source_and_omits_customer_and_load(self):
        shed = self.create_source()
        self.open(shed)
        response = self.client.post(
            reverse("designer_create"),
            {
                "stage": Shed.Status.WISH_LIST,
                "request_id": str(uuid4()),
                "configuration": self.config,
            },
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 201, response.content)
        copy_ = Shed.objects.get(pk=response.json()["shed_id"])
        shed.refresh_from_db()
        self.assertNotEqual(copy_.pk, shed.pk)
        self.assertEqual(copy_.status, Shed.Status.WISH_LIST)
        self.assertEqual(shed.status, Shed.Status.TO_ORDER)
        self.assertNotEqual(copy_.serial, shed.serial)
        self.assertFalse(copy_.customer_code)
        self.assertIsNone(copy_.load_id)
        self.assertEqual(shed.customer_code, "CUST615")
        self.assertIsNotNone(shed.load_id)
        self.assertEqual(
            (copy_.width, copy_.length, copy_.siding_color),
            (shed.width, shed.length, shed.siding_color),
        )

    def test_later_stage_defaults_to_copy_and_refuses_update(self):
        for stage in (Shed.Status.ORDERED, Shed.Status.INVENTORY, Shed.Status.SOLD):
            with self.subTest(stage=stage):
                shed = self.create_source(stage)
                source = self.open(shed).context["designer_source"]
                self.assertFalse(source["can_update"])
                response = self.update(shed, source["token"])
                self.assertEqual(response.status_code, 409)
                shed.refresh_from_db()
                self.assertEqual(shed.status, stage)

    def test_wishlist_and_to_order_offer_update(self):
        for stage in (Shed.Status.WISH_LIST, Shed.Status.TO_ORDER):
            with self.subTest(stage=stage):
                shed = self.create_source(stage)
                self.assertTrue(
                    self.open(shed).context["designer_source"]["can_update"]
                )

    def test_stale_tab_cannot_overwrite_newer_changes(self):
        shed = self.create_source()
        token = self.token(shed)
        colleague_copy = Shed.objects.get(pk=shed.pk)
        colleague_copy.notes = "Customer moved delivery to Friday"
        colleague_copy.save()
        self.config["colors"]["siding"] = "paint:LGray"

        response = self.update(shed, token)

        self.assertEqual(response.status_code, 409)
        self.assertTrue(response.json()["stale"])
        shed.refresh_from_db()
        self.assertEqual(shed.siding_color, "IrOre")

    def test_stale_tab_after_an_option_change(self):
        shed = self.create_source()
        token = self.token(shed)
        shed.option_links.filter(option=self.unmapped).update(quantity=2)
        self.assertEqual(self.update(shed, token).status_code, 409)

    def test_successful_update_returns_a_fresh_token(self):
        shed = self.create_source()
        first = self.update(shed, self.token(shed))
        self.assertEqual(first.status_code, 200, first.content)
        self.config["colors"]["trim"] = "paint:Black"
        second = self.update(shed, first.json()["source_token"])
        self.assertEqual(second.status_code, 200, second.content)
        shed.refresh_from_db()
        self.assertEqual(shed.trim_color, "Black")

    def test_shared_link_alone_cannot_update(self):
        shed = self.create_source()
        token = self.token(shed)
        for bad in ("", "not-a-token", None):
            with self.subTest(token=bad):
                response = self.update(shed, bad)
                self.assertIn(response.status_code, (403, 422))
        colleague = self.make_user("colleague")
        self.client.force_login(colleague)
        self.assertEqual(self.update(shed, token).status_code, 403)
        other = self.create_source()
        self.client.force_login(self.user)
        self.assertEqual(self.update(other, token).status_code, 403)
        forged = signing.dumps(
            {"shed": shed.pk, "user": self.user.pk, "stamp": "x"}, salt="other"
        )
        self.assertEqual(self.update(shed, forged).status_code, 403)
        shed.refresh_from_db()
        self.assertEqual(shed.siding_color, "IrOre")

    def test_token_is_not_part_of_the_shareable_url(self):
        shed = self.create_source()
        response = self.open(shed)
        token = response.context["designer_source"]["token"]
        self.assertNotIn(token, response.request["PATH_INFO"])
        self.assertContains(response, 'id="designer-source"')

    def test_user_without_store_access_gets_no_binding(self):
        shed = self.create_source()
        outsider = User.objects.create_user(username="outsider")
        self.client.force_login(outsider)
        token = signing.dumps(
            {"shed": shed.pk, "user": outsider.pk, "stamp": "x"}, salt=SOURCE_SALT
        )
        self.assertEqual(self.update(shed, token).status_code, 403)

    def test_reopen_keeps_features_and_reflects_crosscut_edits(self):
        shed = self.create_source()
        self.config["walls"]["front"][0]["shutters"] = False
        self.assertEqual(self.update(shed, self.token(shed)).status_code, 200)
        Shed.objects.filter(pk=shed.pk).update(siding_color="LGray", length="16")

        reopened = self.open(shed)
        self.assertIsNone(reopened.context["designer_saved_state"])
        payload = reopened.context["designer_import"]
        state = payload["configuration"]
        self.assertEqual(state["colors"]["siding"], "paint:LGray")
        self.assertEqual(state["length"], 16)
        self.assertEqual(
            payload["fallback_configuration"]["walls"], self.config["walls"]
        )
        self.assertEqual(state["notes"], "Call before delivery")
        self.assertTrue(reopened.context["designer_source"]["can_update"])
        # CrossCut still holds the old siding color for the door, so the door
        # no longer matches the siding and is shown as that explicit color.
        self.assertEqual(state["colors"]["door"], "paint:IrOre")

    def test_invalid_design_rolls_back(self):
        shed = self.create_source()
        before = json.dumps(
            list(shed.option_links.values_list("option_id", "quantity")),
        )
        self.config["walls"]["back"].append({"type": "win30x36", "x": 0})
        response = self.update(shed, self.token(shed))
        self.assertEqual(response.status_code, 422)
        self.assertEqual(
            json.dumps(list(shed.option_links.values_list("option_id", "quantity"))),
            before,
        )

    def test_update_refreshes_signature_and_window_trim_for_both_record_paths(self):
        from inventory.designer_import import inventory_signature, shed_preview

        ShedOption.objects.create(name="Window Trim")
        for existing in (True, False):
            with self.subTest(existing=existing):
                shed = self.create_source()
                if not existing:
                    DesignerCreation.objects.filter(shed=shed).delete()
                self.config["walls"]["front"][0]["windowTrim"] = True
                self.config["colors"]["trim"] = "paint:Black"
                response = self.update(shed, self.token(shed))
                self.assertEqual(response.status_code, 200, response.content)
                shed.refresh_from_db()
                self.assertEqual(shed.window_trim_color, "Black")
                saved = DesignerCreation.objects.get(shed=shed)
                self.assertEqual(
                    saved.inventory_signature,
                    inventory_signature(shed, shed_preview(shed)),
                )
                reopened = self.open(shed)
                self.assertIsNone(reopened.context["designer_import"])
                state = reopened.context["designer_saved_state"]
                self.assertEqual(state["walls"], self.config["walls"])
                self.assertEqual(state["notes"], shed.notes)
                self.assertTrue(reopened.context["designer_source"]["can_update"])

    def test_custom_colors_update_and_survive_a_crosscut_edit(self):
        shed = self.create_source()
        self.config["roof"] = "shingles"
        self.config["colors"].update(siding="#123456", roof="#654321")
        response = self.update(shed, self.token(shed))
        self.assertEqual(response.status_code, 200, response.content)
        shed.refresh_from_db()
        self.assertEqual(shed.siding_color, "custom")
        self.assertEqual(shed.roofing_color, "custom")
        self.assertEqual(shed.door_color, "custom")

        # An unrelated CrossCut edit reopens from inventory, with the same shades.
        Shed.objects.filter(pk=shed.pk).update(notes="New note")
        payload = self.open(shed).context["designer_import"]
        state = payload["configuration"]
        self.assertEqual(state["colors"], self.config["colors"])
        self.assertEqual(state["roof"], "shingles")
        self.assertNotIn("Custom", str(payload["exceptions"]))

        # A color since changed in CrossCut wins over the saved shade.
        Shed.objects.filter(pk=shed.pk).update(siding_color="LGray")
        state = self.open(shed).context["designer_import"]["configuration"]
        self.assertEqual(state["colors"]["siding"], "paint:LGray")
        self.assertEqual(state["colors"]["roof"], "#654321")

    def test_custom_chosen_in_crosscut_can_be_saved_back(self):
        shed = self.create_source()
        Shed.objects.filter(pk=shed.pk).update(siding_color="custom")
        reopened = self.open(shed)
        state = reopened.context["designer_import"]["configuration"]
        self.assertEqual(state["colors"]["siding"], "paint:custom")
        self.config["colors"]["siding"] = state["colors"]["siding"]
        token = reopened.context["designer_source"]["token"]
        response = self.update(shed, token)
        self.assertEqual(response.status_code, 200, response.content)
        shed.refresh_from_db()
        self.assertEqual(shed.siding_color, "custom")

    def test_ned_window_trim_is_kept_only_on_signature_sheds(self):
        miratec = ShedOption.objects.create(name="Miratec Trim", code="SPOWT")
        ned_trim = ShedOption.objects.create(name="NED Trim", code="SONEDWT")
        shed = self.create_source()
        shed.option_links.create(option=ned_trim, quantity=1)
        for window in self.config["walls"]["front"]:
            window["windowTrim"] = True
        response = self.update(shed, self.token(shed))
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(shed.option_links.get(option=ned_trim).quantity, 1)
        self.assertFalse(shed.option_links.filter(option=miratec).exists())

        self.config["trimLevel"] = "newengland"
        response = self.update(shed, self.token(shed))
        self.assertEqual(response.status_code, 200, response.content)
        self.assertFalse(
            shed.option_links.filter(option__in=[miratec, ned_trim]).exists()
        )

    def test_update_removes_miratec_added_by_default(self):
        miratec = ShedOption.objects.create(name="Miratec Trim", code="SPOWT")
        for window in self.config["walls"]["front"]:
            window["windowTrim"] = True
        shed = self.create_source()
        shed.option_links.create(option=miratec, quantity=2)
        response = self.update(shed, self.token(shed))
        self.assertEqual(response.status_code, 200, response.content)
        self.assertFalse(shed.option_links.filter(option=miratec).exists())

    def test_mini_barn_keeps_ned_trim_and_adds_miratec_to_other_windows(self):
        miratec = ShedOption.objects.create(name="Miratec Trim", code="SPOWT")
        ned_trim = ShedOption.objects.create(name="NED Trim", code="SONEDWT")
        self.config["style"] = "mini-barn"
        self.config["walls"]["right"] = [{"type": "win18x27", "x": x} for x in (-3, 3)]
        self.config["walls"]["front"] = []
        shed = self.create_source()
        shed.option_links.create(option=ned_trim, quantity=1)
        for window in self.config["walls"]["right"]:
            window["windowTrim"] = True
        response = self.update(shed, self.token(shed))
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(shed.option_links.get(option=ned_trim).quantity, 1)
        self.assertEqual(shed.option_links.get(option=miratec).quantity, 1)

    def test_inventory_opening_edit_uses_current_options_and_bound_fallback(self):
        shed = self.create_source()
        self.assertEqual(self.update(shed, self.token(shed)).status_code, 200)
        shed.option_links.filter(option=self.window).update(quantity=1)
        reopened = self.open(shed)
        self.assertIsNone(reopened.context["designer_saved_state"])
        options = reopened.context["designer_import"]["options"]
        windows = [o for o in options if o.get("designer_type") == "win18x27"]
        self.assertEqual(windows[0]["quantity"], 1)
        self.assertTrue(reopened.context["designer_source"]["token"])

    def test_nullable_inventory_notes_reopen_as_text_without_changing_inventory(self):
        shed = self.create_source()
        Shed.objects.filter(pk=shed.pk).update(notes=None)
        self.config["notes"] = ""
        reopened = self.open(shed)
        self.assertEqual(
            reopened.context["designer_import"]["configuration"]["notes"], ""
        )
        self.assertEqual(
            self.update(shed, reopened.context["designer_source"]["token"]).status_code,
            200,
        )
        reopened = self.open(shed)
        self.assertEqual(reopened.context["designer_saved_state"]["notes"], "")
        shed.refresh_from_db()
        self.assertIsNone(shed.notes)

    def test_catalog_mapping_changes_door_and_preserves_unmapped_options(self):
        standard = ShedOption.objects.create(name="5' Painted Door", code="SPODD5")
        deluxe = ShedOption.objects.create(name="5' Deluxe Double Door", code="SODDD5")
        self.config["walls"]["front"].append({"type": "double5", "x": 0})
        shed = self.create_source()
        self.assertTrue(shed.option_links.filter(option=standard).exists())
        token = self.token(shed)
        self.config["trimLevel"] = "newengland"
        response = self.update(shed, token)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertFalse(shed.option_links.filter(option=standard).exists())
        self.assertTrue(shed.option_links.filter(option=deluxe).exists())
        self.assertTrue(shed.option_links.filter(option=self.unmapped).exists())

    def test_update_cannot_silently_collapse_multiple_dormers(self):
        self.config.update(style="classic", trimLevel="newengland")
        shed = self.create_source()
        option = ShedOption.objects.get(code="SOCD")
        link = shed.option_links.create(option=option, quantity=2)
        response = self.update(shed, self.token(shed))
        self.assertEqual(response.status_code, 422, response.content)
        self.assertIn("multiple dormers", response.json()["error"])
        link.refresh_from_db()
        self.assertEqual(link.quantity, 2)

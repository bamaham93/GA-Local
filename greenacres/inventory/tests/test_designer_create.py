"""Create through the Designer endpoints against isolated inventory records."""

from uuid import uuid4

from django.contrib.auth.models import Group, User
from django.core import mail
from django.test import TestCase
from django.urls import reverse
from inventory.models import FloorplanPlacement, Shed, ShedOption
from stores.models import Store


class DesignerCreateTests(TestCase):
    def setUp(self):
        self.store = Store.objects.create(name="Designer Test", code="designer-test")
        self.user = User.objects.create_user(username="designer-create")
        self.user.groups.add(Group.objects.create(name="Store: Designer Test"))
        self.client.force_login(self.user)
        self.window = ShedOption.objects.create(name="18x27 Window", is_locatable=True)
        ShedOption.objects.create(name="Shutters")
        self.config = {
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

    def create(self, stage, **extra):
        payload = {
            "stage": stage,
            "request_id": str(uuid4()),
            "configuration": self.config,
        }
        return self.client.post(
            reverse("designer_create"), payload | extra, content_type="application/json"
        )

    def test_both_stages_round_trip_and_retries(self):
        for stage in (Shed.Status.WISH_LIST, Shed.Status.TO_ORDER):
            key = str(uuid4())
            result = self.create(stage, request_id=key)
            self.assertEqual(result.status_code, 201, result.content)
            shed = Shed.objects.get(pk=result.json()["shed_id"])
            self.assertEqual((shed.status, shed.store), (stage, self.store))
            self.assertTrue(shed.serial)
            self.assertFalse(shed.customer_code)
            self.assertIsNone(shed.order_date)
            self.assertIsNone(shed.load_id)
            windows = shed.option_links.get(option=self.window)
            self.assertEqual(windows.quantity, 2)
            self.assertEqual(shed.option_links.get(option__name="Shutters").quantity, 1)
            self.assertEqual(
                FloorplanPlacement.objects.filter(option_assignment=windows).count(), 2
            )
            reopened = self.client.get(reverse("designer_open", args=[shed.pk]))
            self.assertEqual(reopened.context["designer_saved_state"], self.config)
            retry = self.create(stage, request_id=key)
            self.assertEqual(retry.status_code, 200)
            self.assertEqual(retry.json()["shed_id"], shed.pk)
        self.assertEqual(Shed.objects.count(), 2)
        self.assertEqual(len(mail.outbox), 0)

    def test_invalid_configuration_rolls_back(self):
        self.config["width"] = 999
        response = self.create(Shed.Status.WISH_LIST)
        self.assertEqual(response.status_code, 422)
        self.assertIn("width", str(response.json()).lower())
        self.assertFalse(Shed.objects.exists())

    def test_unauthorized_store_is_rejected(self):
        other = Store.objects.create(name="Other", code="other")
        response = self.create(Shed.Status.TO_ORDER, store_id=other.pk)
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Shed.objects.exists())

    def test_missing_catalog_option_rolls_back_receipt_and_all_inventory_rows(self):
        from inventory.models import DesignerCreation

        self.config["walls"]["back"].append({"type": "garage", "x": 0})
        response = self.create(Shed.Status.TO_ORDER)
        self.assertEqual(response.status_code, 422)
        self.assertFalse(DesignerCreation.objects.exists())
        self.assertFalse(Shed.objects.exists())

    def test_request_cannot_be_reused_for_another_stage(self):
        key = str(uuid4())
        self.assertEqual(
            self.create(Shed.Status.TO_ORDER, request_id=key).status_code, 201
        )
        conflict = self.create(Shed.Status.WISH_LIST, request_id=key)
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(Shed.objects.count(), 1)

    def test_unmapped_vent_cannot_create_an_incomplete_order(self):
        self.config["vents"] = {"cupola": "large", "gable": "garden"}
        response = self.create(Shed.Status.TO_ORDER)
        self.assertEqual(response.status_code, 422)
        self.assertIn("cupola", response.json()["error"])
        self.assertFalse(Shed.objects.exists())

    def test_notes_edit_fallback_includes_current_notes_and_saved_opening_treatments(self):
        self.config["notes"] = "Original Designer note"
        response = self.create(Shed.Status.WISH_LIST)
        self.assertEqual(response.status_code, 201, response.content)
        shed = Shed.objects.get(pk=response.json()["shed_id"])
        shed.notes = "Updated CrossCut note"
        shed.save(update_fields=["notes"])

        reopened = self.client.get(reverse("designer_open", args=[shed.pk]))
        self.assertEqual(reopened.status_code, 200)
        payload = reopened.context["designer_import"]
        self.assertEqual(payload["configuration"]["notes"], "Updated CrossCut note")
        self.assertEqual(payload["fallback_configuration"], self.config)

    def test_deluxe_door_matches_trim_and_current_inventory_edits_take_precedence(self):
        self.config["trimLevel"] = "newengland"
        self.config["walls"]["front"][0]["windowTrim"] = True
        ShedOption.objects.create(name="Window Trim")
        response = self.create(Shed.Status.WISH_LIST)
        self.assertEqual(response.status_code, 201, response.content)
        shed = Shed.objects.get(pk=response.json()["shed_id"])
        self.assertEqual(shed.door_color, shed.trim_color)
        self.assertEqual(shed.window_trim_color, shed.trim_color)
        shed.width = "10"
        shed.save()
        reopened = self.client.get(reverse("designer_open", args=[shed.pk]))
        self.assertIsNone(reopened.context["designer_saved_state"])
        self.assertEqual(
            reopened.context["designer_import"]["configuration"]["width"], 10
        )

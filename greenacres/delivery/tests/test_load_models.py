from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from inventory.models import Shed, ShedOption, ShedOptionAssignment, TruckLoad


class LoadShedModelTests(TestCase):
    """Facts Load Review sends so the browser can draw each shed as the Designer does."""

    def setUp(self):
        self.load = TruckLoad.objects.create(load_number=12, year=2026)
        self.client.force_login(get_user_model().objects.create_user("planner"))
        self.url = reverse("load_shed_models", args=[self.load.pk])

    def shed(self, serial="LM-1", **values):
        values = {
            "style": Shed.Style.A_FRAME,
            "width": "10",
            "length": "12",
            "roofing_color": "CGray",
            "status": Shed.Status.ORDERED,
            "load": self.load,
            **values,
        }
        return Shed.objects.create(serial=serial, **values)

    def option(self, shed, code, name, **values):
        option, _ = ShedOption.objects.get_or_create(code=code, defaults={"name": name})
        return ShedOptionAssignment.objects.create(
            shed=shed, option=option, quantity=1, **values
        )

    def models(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        return response.json()["sheds"]

    def test_door_location_stands_in_for_an_unsaved_position(self):
        for location, wall, rule in (
            ("side", "front", "side door to the right"),
            ("both", "front", "side door to the right"),
            ("gable", "left", "gable door to the rear"),
        ):
            with self.subTest(location=location):
                shed = self.shed(f"LM-{location}", door_location=location)
                door = self.option(shed, "SPODD5", "5' Painted Door")
                model = self.models()[str(shed.pk)]
                self.assertEqual(model["door_walls"], {f"{door.pk}:1": wall})
                self.assertEqual(model["loading"]["rule"], rule)
                self.assertEqual(model["loading"]["rear"], "left")

    def test_nothing_recorded_stays_unknown(self):
        shed = self.shed()
        self.option(shed, "SPODD5", "5' Painted Door")
        model = self.models()[str(shed.pk)]
        self.assertEqual(model["door_walls"], {})
        self.assertIsNone(model["loading"]["rear"])
        self.assertEqual(model["loading"]["reason"], "A door has no recorded wall")

    def test_free_text_is_not_sent(self):
        shed = self.shed(notes="Private delivery note")
        self.option(shed, "SPODD5", "5' Painted Door", note="Private option note")
        response = self.client.get(self.url)
        self.assertNotContains(response, "Private")

    def test_kits_and_unknown_styles_give_a_reason(self):
        kit = self.shed("LM-KIT")
        self.option(kit, "SOBOS", "Build On Site")
        inside = self.shed("LM-INSIDE", contained_in_shed=kit)
        models = self.models()
        self.assertIn("kit", models[str(kit.pk)]["reason"])
        self.assertNotIn(str(inside.pk), models)

    def test_reading_changes_nothing_and_needs_a_sign_in(self):
        shed = self.shed()
        before = Shed.objects.filter(pk=shed.pk).values().get()
        self.models()
        self.assertEqual(before, Shed.objects.filter(pk=shed.pk).values().get())
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)

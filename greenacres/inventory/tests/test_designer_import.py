"""Read-only CrossCut to Designer translation tests."""

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from inventory.designer_import import convert_placement, shed_preview
from inventory.models import FloorplanPlacement, Shed, ShedOption, ShedOptionAssignment


class DesignerImportTests(TestCase):
    def setUp(self):
        self.shed = Shed.objects.create(
            serial="LS123456",
            width="12",
            length="20",
            style=Shed.Style.MINI_BARN,
            status=Shed.Status.TO_ORDER,
            siding_painted=True,
            siding_color="IrOre",
            trim_color="LGray",
            roofing_color="DBla",
            NED=False,
        )
        self.user = User.objects.create_user(
            username="designer-preview", password="pass"
        )
        self.url = reverse("designer_import_preview", args=[self.shed.pk])

    def test_requires_authentication_and_is_read_only(self):
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.client.force_login(self.user)
        self.assertEqual(self.client.post(self.url).status_code, 405)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["configuration"]["style"], "mini-barn")
        self.assertEqual(
            response.json()["configuration"]["colors"]["roof"], "roof:DBla"
        )
        self.shed.refresh_from_db()
        self.assertEqual(self.shed.status, Shed.Status.TO_ORDER)

    def test_four_walls_keep_off_center_positions_and_reject_bad_edges(self):
        examples = (
            ("front", 2, 0, "left", -4),
            ("back", 2, 20, "right", 4),
            ("left", 0, 3, "front", 7),
            ("right", 12, 3, "back", -7),
        )
        for wall, px, py, target, offset in examples:
            with self.subTest(wall=wall):
                placement = FloorplanPlacement(wall=wall, pos_x=px, pos_y=py)
                self.assertEqual(
                    convert_placement(placement, 12, 20), {"wall": target, "x": offset}
                )
        self.assertIsNone(
            convert_placement(
                FloorplanPlacement(wall="front", pos_x=2, pos_y=1), 12, 20
            )
        )

    def test_repeated_windows_preserve_assignment_occurrences_and_unknown_option(self):
        window = ShedOption.objects.create(name="18x27 Window", is_locatable=True)
        assignment = ShedOptionAssignment.objects.create(
            shed=self.shed, option=window, quantity=3
        )
        FloorplanPlacement.objects.create(
            shed=self.shed,
            option_assignment=assignment,
            placement_index=2,
            pos_x=0,
            pos_y=3,
            wall="left",
        )
        unknown = ShedOption.objects.create(name="Customer Special Shelf")
        ShedOptionAssignment.objects.create(shed=self.shed, option=unknown, quantity=1)
        payload = shed_preview(self.shed)
        self.assertEqual(
            [
                item["placement"] is None
                for item in payload["options"][0]["occurrences"]
            ],
            [True, False, True],
        )
        self.assertEqual(
            payload["configuration"]["walls"]["front"][0]["type"], "win18x27"
        )
        self.assertEqual(payload["options"][1]["mapping"], "text")
        self.assertIn("Customer Special Shelf", str(payload["exceptions"]))

    def test_custom_roof_is_not_inferred_as_metal(self):
        self.shed.roofing_color = "custom"
        self.shed.save(update_fields=["roofing_color"])
        payload = shed_preview(self.shed)
        self.assertIsNone(payload["configuration"]["roof"])
        self.assertTrue(payload["exceptions"])

    def test_import_recognizes_code_and_exact_fiberglass_configuration(self):
        option, _ = ShedOption.objects.get_or_create(
            designer_mapping="single.fiberglass.15lite.ph80",
            defaults={"name": "Test fiberglass prehung 15-lite", "is_locatable": True},
        )
        assignment = ShedOptionAssignment.objects.create(shed=self.shed, option=option)
        FloorplanPlacement.objects.create(
            shed=self.shed,
            option_assignment=assignment,
            placement_index=1,
            pos_x=6,
            pos_y=0,
            wall="front",
        )
        payload = shed_preview(self.shed)
        opening = payload["configuration"]["walls"]["left"][0]
        self.assertEqual(opening["type"], "single")
        self.assertEqual(
            (opening["finish"], opening["lite"], opening["hung"]),
            ("fiberglass", "15lite", "ph80"),
        )

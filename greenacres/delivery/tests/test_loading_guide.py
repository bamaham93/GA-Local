from datetime import date
from types import SimpleNamespace
from unittest.mock import patch

from delivery.services.load_visualization import build_load_visualization
from delivery.services.loading_guide import build_loading_guide, cargo_rows
from django.test import SimpleTestCase, TestCase
from inventory.models import ExtraLoadItem, Shed, TruckLoad
from pypdf import PdfReader


class LoadingGuideTests(SimpleTestCase):
    def test_ground_height_matches_rendered_coordinates_with_custom_trailer(self):
        top = Shed(
            pk=1,
            serial="TOP",
            width="8",
            length="8",
            style=Shed.Style.CAPE_COD,
            door_location=Shed.DoorLocation.SIDE,
            overall_height_override_inches=102,
        )
        lower = Shed(
            pk=2,
            serial="REAR",
            width="10",
            length="10",
            style=Shed.Style.A_FRAME,
            door_location=Shed.DoorLocation.BOTH,
            NED=True,
            overall_height_override_inches=130,
        )
        for shed in (top, lower):
            shed._prefetched_objects_cache = {"options": []}
        config = {
            "_trailer": {
                "top_length_ft": "10",
                "lower_length_ft": "43",
                "top_height_inches": 55,
                "lower_height_inches": 38,
            }
        }
        with patch(
            "delivery.services.load_planner._build_base_height_map", return_value={}
        ):
            data = build_load_visualization(
                [top],
                [lower],
                [],
                item_configs=config,
                height_settings={
                    "top_deck_height_inches": 55,
                    "lower_deck_height_inches": 38,
                    "caution_threshold_inches": 144,
                    "warning_threshold_inches": 156,
                    "danger_threshold_inches": 168,
                    "caution_message": "Caution",
                    "warning_message": "Warning",
                    "danger_message": "Danger",
                },
            )
        self.assertEqual(data["highest_point"]["label"], "REAR")
        self.assertEqual(data["highest_point"]["height_inches"], 168)
        top_box = data["decks"][0]["boxes"][0]
        lower_box = data["decks"][1]["boxes"][0]
        self.assertEqual(
            (
                top_box["shed_style"],
                top_box["shed_trim_level"],
                top_box["shed_size"],
                top_box["shed_door_location"],
            ),
            ("Cape Cod", "Signature", "8 x 8 ft", "side"),
        )
        self.assertEqual(lower_box["shed_trim_level"], "Deluxe")
        self.assertEqual(lower_box["shed_door_location"], "both")
        for deck in data["decks"]:
            for box in deck["boxes"]:
                self.assertEqual(
                    box["ground_height_inches"],
                    deck["height_inches"] + box["shed_height_inches"],
                )

    def test_pdf_diagram_has_bold_serial_and_specs_without_position_codes(self):
        load = SimpleNamespace(
            year=2026, load_number=53, received_date=None, item_configs={}
        )
        box = {
            "kind": "shed",
            "id": 10,
            "label": "GA-1234",
            "length": 10,
            "x": 0,
            "ground_height_inches": 156,
            "front_eaves_inches": 0,
            "rear_eaves_inches": 0,
            "clamp_inches": 0,
            "margin_inches": 0,
            "shed_style": "Cape Cod",
            "shed_trim_level": "Deluxe",
            "shed_size": "10 x 10 ft",
            "shed_door_location": "both",
        }
        data = {
            "decks": [
                {
                    "name": "top",
                    "length": 10,
                    "height_inches": 60,
                    "used": 10,
                    "boxes": [box],
                },
                {
                    "name": "lower",
                    "length": 43,
                    "height_inches": 36,
                    "used": 0,
                    "boxes": [],
                },
            ],
            "highest_point": None,
            "height_alerts": [],
            "overhang_alerts": [],
            "unplaced": [],
        }
        rows = [
            (
                "Top deck",
                "GA-1234",
                "Cape Cod",
                "10 x 10",
                "Clay",
                "White",
                "Black",
                "C123",
                "No",
            ),
        ]
        with patch("delivery.services.loading_guide.cargo_rows", return_value=rows):
            pdf = build_loading_guide(load, data, 10, 10, date(2026, 12, 28))
        page = PdfReader(pdf).pages[0]
        fonts = []

        def collect_font(text, cm, tm, font, font_size):
            if font is not None:
                fonts.append((text.strip(), str(font.get("/BaseFont"))))

        text = page.extract_text(visitor_text=collect_font)
        for value in (
            "GA-1234", "Cape Cod", "Deluxe", "10 x 10 ft", "Door: both", "Top deck"
        ):
            self.assertIn(value, text)
        self.assertNotRegex(text, r"\b[TL]\d+\b")
        self.assertIn(("GA-1234", "/Helvetica-Bold"), fonts)
        self.assertIn(("Door: both", "/Helvetica"), fonts)

    def test_pdf_header_manifest_and_pagination(self):
        load = SimpleNamespace(
            year=2026, load_number=53, received_date=None, item_configs={}
        )
        data = {
            "decks": [
                {
                    "name": "top",
                    "length": 10,
                    "height_inches": 60,
                    "used": 0,
                    "boxes": [],
                },
                {
                    "name": "lower",
                    "length": 43,
                    "height_inches": 36,
                    "used": 0,
                    "boxes": [],
                },
            ],
            "highest_point": None,
            "height_alerts": [],
            "overhang_alerts": [],
            "unplaced": [],
        }
        rows = [
            (
                "Inside HOST",
                "KIT123",
                "Classic (KIT)",
                "8 x 10",
                "Clay",
                "White",
                "Black",
                "C123",
                "—",
            )
        ]
        with patch("delivery.services.loading_guide.cargo_rows", return_value=rows):
            pdf = build_loading_guide(load, data, 12, 48, date(2026, 12, 28))
        reader = PdfReader(pdf)
        self.assertEqual(len(reader.pages), 1)
        text = reader.pages[0].extract_text()
        for value in (
            "2026-53",
            "48 ft",
            "Dec 28, 2026",
            "Inside HOST",
            "KIT123",
            "C123",
        ):
            self.assertIn(value, text)
        with patch(
            "delivery.services.loading_guide.cargo_rows", return_value=rows * 70
        ):
            pdf = build_loading_guide(load, data, 12, 48, date(2026, 12, 28))
        reader = PdfReader(pdf)
        self.assertGreater(len(reader.pages), 1)
        self.assertEqual(
            sum(p.extract_text().count("KIT123") for p in reader.pages), 70
        )


class LoadingGuideCargoTests(TestCase):
    def test_contained_cargo_without_direct_load_is_listed_once(self):
        load = TruckLoad.objects.bulk_create([TruckLoad(year=2026, load_number=53)])[0]
        host = Shed.objects.bulk_create(
            [
                Shed(
                    serial="HOST",
                    width="10",
                    length="12",
                    style="Class",
                    status=Shed.Status.ORDERED,
                    load=load,
                )
            ]
        )[0]
        Shed.objects.bulk_create(
            [
                Shed(
                    serial="CHILD",
                    width="8",
                    length="10",
                    style="Class",
                    status=Shed.Status.ORDERED,
                    contained_in_shed=host,
                )
            ]
        )
        extra = ExtraLoadItem.objects.create(
            name="Furniture", serial="EXTRA", load=load
        )
        extra.contained_in_sheds.add(host)
        data = {"decks": [{"boxes": [{"kind": "shed", "id": host.pk}]}, {"boxes": []}]}
        rows = cargo_rows(load, data)
        self.assertEqual(len(rows), 3)
        self.assertIn(("Top deck", "HOST"), [(row[0], row[1]) for row in rows])
        self.assertIn(("Inside HOST", "CHILD"), [(row[0], row[1]) for row in rows])
        self.assertIn(("Inside HOST", "EXTRA"), [(row[0], row[1]) for row in rows])

    def test_manifest_uses_deck_names_and_preserves_planned_order(self):
        load = TruckLoad.objects.bulk_create(
            [TruckLoad(year=2026, load_number=54)]
        )[0]
        sheds = Shed.objects.bulk_create(
            [
                Shed(
                    serial=serial,
                    width="10",
                    length="10",
                    style="Class",
                    status=Shed.Status.ORDERED,
                    load=load,
                )
                for serial in ("Z-TOP", "Z-LOWER", "A-LOWER")
            ]
        )
        top, first, second = sheds
        data = {
            "decks": [
                {"boxes": [{"kind": "shed", "id": top.pk}]},
                {
                    "boxes": [
                        {"kind": "shed", "id": first.pk},
                        {"kind": "shed", "id": second.pk},
                    ]
                },
            ]
        }
        self.assertEqual(
            [(row[0], row[1]) for row in cargo_rows(load, data)],
            [
                ("Top deck", "Z-TOP"),
                ("Lower deck", "Z-LOWER"),
                ("Lower deck", "A-LOWER"),
            ],
        )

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
            overall_height_override_inches=102,
        )
        lower = Shed(
            pk=2,
            serial="REAR",
            width="10",
            length="10",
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
        for deck in data["decks"]:
            for box in deck["boxes"]:
                self.assertEqual(
                    box["ground_height_inches"],
                    deck["height_inches"] + box["shed_height_inches"],
                )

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
        self.assertIn(("T1", "HOST"), [(row[0], row[1]) for row in rows])
        self.assertIn(("Inside HOST", "CHILD"), [(row[0], row[1]) for row in rows])
        self.assertIn(("Inside HOST", "EXTRA"), [(row[0], row[1]) for row in rows])

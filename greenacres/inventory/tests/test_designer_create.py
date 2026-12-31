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

        self.config["walls"]["back"].append({"type": "win30x36", "x": 0})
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

    def test_notes_edit_fallback_includes_current_notes_and_saved_opening_treatments(
        self,
    ):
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

    def test_live_catalog_default_design_uses_actual_codes(self):
        # The exact display names and duplicate window code from the supplied
        # Dec. 19 CrossCut catalog screenshots.
        self.window.delete()
        records = [
            ("5' Painted Door", "SPODD5"),
            ("Window: 24x26", "SOW2436"),
            ("Window: 24x36", "SOW2436"),
            ("Miratec Window Trim", "SPOWT"),
            ("Vinyl Shutters (pair)", "SOVS"),
        ]
        for name, code in records:
            ShedOption.objects.create(name=name, code=code)
        self.consolidate_window_option()
        self.config.update(width=10, length=16)
        self.config["walls"]["front"] = [
            {"type": "double5", "x": 0},
            {"type": "win24x36", "x": -5, "windowTrim": True},
            {"type": "win24x36", "x": 5, "windowTrim": True, "shutters": True},
        ]
        for stage in (Shed.Status.WISH_LIST, Shed.Status.TO_ORDER):
            response = self.create(stage)
            self.assertEqual(response.status_code, 201, response.content)
            shed = Shed.objects.get(pk=response.json()["shed_id"])
            self.assertEqual(shed.door_location, Shed.DoorLocation.SIDE)
            self.assertEqual(
                dict(shed.option_links.values_list("option__code", "quantity")),
                {"SPODD5": 1, "SOW2436": 2, "SOVS": 1},
            )
            self.assertFalse(
                shed.option_links.filter(option__name__iexact="Window: 24x26").exists()
            )
            self.assertEqual(FloorplanPlacement.objects.filter(shed=shed).count(), 3)

    def test_miratec_is_only_for_windows_without_default_trim(self):
        from inventory.designer_import import STYLE_IDS

        ShedOption.objects.create(name="Miratec Window Trim", code="SPOWT")
        window = {"type": "win18x27", "x": 0}
        for style in sorted(set(STYLE_IDS.values())):
            for trimmed in (True, False):
                with self.subTest(style=style, trimmed=trimmed):
                    self.config.update(style=style)
                    if style == "double-wide-garage":
                        self.config.update(width=24, length=24)
                    else:
                        self.config.update(width=12, length=20)
                    self.config["walls"] = {
                        "front": [],
                        "back": [],
                        "left": [],
                        "right": [{**window, "windowTrim": trimmed}],
                    }
                    response = self.create(Shed.Status.WISH_LIST)
                    self.assertEqual(response.status_code, 201, response.content)
                    shed = Shed.objects.get(pk=response.json()["shed_id"])
                    self.assertEqual(
                        shed.option_links.filter(option__code="SPOWT").exists(),
                        style == "mini-barn" and trimmed,
                    )
                    self.assertEqual(
                        shed.window_trim_color or "",
                        shed.trim_color if trimmed else "",
                    )

    def test_custom_swatches_save_as_custom(self):
        self.config["colors"] = {
            "siding": "#123456",
            "trim": "#ABCDEF",
            "roof": "#654321",
            "door": "match",
            "shutter": "#0f0f0f",
        }
        response = self.create(Shed.Status.WISH_LIST)
        self.assertEqual(response.status_code, 201, response.content)
        shed = Shed.objects.get(pk=response.json()["shed_id"])
        for field in (
            "siding_color",
            "trim_color",
            "roofing_color",
            "door_color",
            "shutter_color",
        ):
            self.assertEqual(getattr(shed, field), "custom", field)
        reopened = self.client.get(reverse("designer_open", args=[shed.pk]))
        self.assertEqual(reopened.context["designer_saved_state"], self.config)

    def test_deluxe_door_is_distinct_and_deluxe_trim_is_not_an_option(self):
        for name, code in (
            ("5' Painted Door", "SPODD5"),
            ("5' Deluxe Double Door", "SODDD5"),
            ("Miratec Window Trim", "SPOWT"),
            ("New England Window Trim - Per Window", "SONEDWT"),
        ):
            ShedOption.objects.create(name=name, code=code)
        self.config["trimLevel"] = "newengland"
        self.config["walls"]["front"].append({"type": "double5", "x": 0})
        self.config["walls"]["front"][0]["windowTrim"] = True
        response = self.create(Shed.Status.TO_ORDER)
        self.assertEqual(response.status_code, 201, response.content)
        shed = Shed.objects.get(pk=response.json()["shed_id"])
        codes = set(shed.option_links.values_list("option__code", flat=True))
        self.assertIn("SODDD5", codes)
        self.assertFalse({"SPODD5", "SPOWT", "SONEDWT"} & codes)
        self.assertEqual(shed.window_trim_color, shed.trim_color)

    def test_upgrades_map_to_codes_and_seeded_features(self):
        from importlib import import_module
        from types import SimpleNamespace

        from django.apps import apps
        from django.db import connection

        migration = import_module(
            "inventory.migrations.0096_shedoption_designer_mapping"
        )
        migration.seed_missing_options(apps, SimpleNamespace(connection=connection))
        for name, code in (
            ("Raised Wall - 12", "SORW12"),
            ("Gable Vent", "SPOGV"),
            ("Cupola 21", "SOC21"),
            ("Treated Floor", "SOTF"),
            ("Pressure Treated Floor", "SOPT"),
            ("4' Loft - 2x6 Joists", "SOR4S"),
            ("Workbench - 24", "SOWB2"),
            ("Board And Batten Siding", "SPOBB"),
        ):
            ShedOption.objects.create(name=name, code=code)
        self.config.update(
            siding="batten",
            wallRaise=12,
            flooring="treated",
            interior=["loft4_2x6", "workbench"],
            vents={"gable": "painted", "cupola": "medium", "copper": True},
            porch=True,
        )
        self.config["walls"]["left"] = [
            {
                "type": "single",
                "x": 0,
                "finish": "fiberglass",
                "lite": "15lite",
                "hung": "slab",
            }
        ]
        self.config["walls"]["back"] = [{"type": "garage", "x": 0}]
        self.config["garageDoor"] = {
            "style": "homestead",
            "panel": "lp",
            "windows": "cascade",
            "color": "black",
        }
        response = self.create(Shed.Status.TO_ORDER)
        self.assertEqual(response.status_code, 201, response.content)
        shed = Shed.objects.get(pk=response.json()["shed_id"])
        self.assertEqual(shed.door_location, Shed.DoorLocation.BOTH)
        codes = set(shed.option_links.values_list("option__code", flat=True))
        self.assertTrue(
            {"SORW12", "SPOGV", "SOC21", "SOTF", "SOR4S", "SOWB2", "SPOBB"} <= codes
        )
        self.assertNotIn("SOPT", codes)
        self.assertEqual(shed.option_links.get(option__code="SPOGV").quantity, 2)
        seeded = set(
            shed.option_links.filter(option__code__isnull=True).values_list(
                "option__designer_mapping", flat=True
            )
        )
        self.assertTrue(
            {
                "single.fiberglass.15lite.slab",
                "garage",
                "garage_homestead",
                "garage_long_panel",
                "garage_window_cascade",
                "garage_color_black",
                "porch",
                "cupola_copper",
            }
            <= seeded
        )

    def test_generic_loft_requires_exact_variant(self):
        self.config["interior"] = ["loft"]
        response = self.create(Shed.Status.TO_ORDER)
        self.assertEqual(response.status_code, 422)
        self.assertIn("loft variants", response.json()["error"])
        self.assertFalse(Shed.objects.exists())

    def test_seed_migration_is_idempotent_and_corrects_partition_code(self):
        from importlib import import_module
        from types import SimpleNamespace

        from django.apps import apps
        from django.db import connection

        migration = import_module(
            "inventory.migrations.0096_shedoption_designer_mapping"
        )
        partition = ShedOption.objects.create(
            name="Partition - 14' Wide", code="Partition - 14' Wide"
        )
        editor = SimpleNamespace(connection=connection)
        migration.seed_missing_options(apps, editor)
        migration.seed_missing_options(apps, editor)
        partition.refresh_from_db()
        self.assertEqual(partition.code, "SOP14")
        garage = ShedOption.objects.get(designer_mapping="garage")
        self.assertIsNone(garage.code)
        self.assertTrue(garage.is_locatable)
        self.assertEqual(garage.floorplan_width_ft, 9)

    def consolidate_window_option(self):
        from importlib import import_module
        from types import SimpleNamespace

        from django.apps import apps
        from django.db import connection

        migration = import_module("inventory.migrations.0097_consolidate_window_option")
        migration.consolidate_window_option(
            apps, SimpleNamespace(connection=connection)
        )

    def test_gable_vents_are_individual_products_even_when_renamed(self):
        for vent, code in (
            ("painted", "SPOGV"),
            ("vinyl", "SVOGV"),
            ("deluxe", "SODGV"),
            ("garden", "SOGV"),
        ):
            with self.subTest(vent=vent):
                option = ShedOption.objects.create(
                    name=f"Renamed product {code}", code=code
                )
                self.config["vents"] = {"gable": vent}
                response = self.create(Shed.Status.TO_ORDER)
                self.assertEqual(response.status_code, 201, response.content)
                shed = Shed.objects.get(pk=response.json()["shed_id"])
                self.assertEqual(shed.option_links.get(option=option).quantity, 2)

    def test_window_duplicate_consolidation_keeps_quantities_and_placements(self):
        typo = ShedOption.objects.create(name="Window: 24x26", code="SOW2436")
        correct = ShedOption.objects.create(name="Window: 24x36", code="SOW2436")
        # Create an ordinary shed, then reproduce the two legacy assignments.
        response = self.create(Shed.Status.TO_ORDER)
        self.assertEqual(response.status_code, 201, response.content)
        shed = Shed.objects.get(pk=response.json()["shed_id"])
        target = shed.option_links.create(option=correct, quantity=1, note="First")
        source = shed.option_links.create(option=typo, quantity=2, note="Second")
        placements = [
            FloorplanPlacement.objects.create(
                shed=shed,
                option_assignment=assignment,
                placement_index=index,
                wall="left",
                pos_x=0,
                pos_y=y,
            )
            for assignment, index, y in ((target, 1, 2), (source, 1, 4), (source, 2, 6))
        ]
        self.consolidate_window_option()
        self.consolidate_window_option()
        target.refresh_from_db()
        self.assertEqual(target.quantity, 3)
        self.assertEqual(target.note, "First / Second")
        self.assertFalse(ShedOption.objects.filter(pk=typo.pk).exists())
        for index, p in enumerate(placements, 1):
            p.refresh_from_db()
            self.assertEqual(p.option_assignment_id, target.pk)
            self.assertEqual(p.placement_index, index)
            self.assertEqual(p.pos_y, index * 2)

    def test_window_consolidation_keeps_conflicting_metadata_for_review(self):
        typo = ShedOption.objects.create(name="Window: 24x26", code="SOW2436")
        correct = ShedOption.objects.create(name="Window: 24x36", code="SOW2436")
        response = self.create(Shed.Status.TO_ORDER)
        self.assertEqual(response.status_code, 201, response.content)
        shed = Shed.objects.get(pk=response.json()["shed_id"])
        shed.option_links.create(option=correct, quantity=1, window_grid_color="Whi")
        source = shed.option_links.create(
            option=typo, quantity=2, window_grid_color="Black"
        )
        self.consolidate_window_option()
        source.refresh_from_db()
        typo.refresh_from_db()
        self.assertEqual(source.window_grid_color, "Black")
        self.assertEqual(source.quantity, 2)
        self.assertIsNone(typo.code)
        self.assertEqual(typo.designer_mapping, "unmapped")

    def test_admin_rejects_new_duplicate_ebms_code(self):
        from inventory.admin import ShedOptionAdminForm

        original = ShedOption.objects.create(name="Original vent", code="SPOGV")
        form = ShedOptionAdminForm(data={"name": "Duplicate vent", "code": "spogv"})
        self.assertFalse(form.is_valid())
        self.assertIn("code", form.errors)
        existing = ShedOptionAdminForm(
            instance=original, data={"name": "New display name", "code": "SPOGV"}
        )
        self.assertTrue(existing.is_valid(), existing.errors)

    def test_confirmed_ebms_code_corrections_preserve_existing_assignments(self):
        from importlib import import_module
        from types import SimpleNamespace

        from django.apps import apps
        from django.db import connection
        from inventory.designer_option_mapping import option_mapping

        # Recreate the catalog as it existed before 0098 and the 0101 seeds.
        ShedOption.objects.filter(code__in=["SOCD", "SOTD"]).delete()
        records = [
            ("6' Wide Loft", "SOR6", "SOL6", "loft_6"),
            ("6' Wide Loft, 2x4 Joists", "SOR6-2X4", "SOL6-2X4", "loft_6_2x4"),
            ("Ramp For 5' Door", "SOR5", "SOR5", None),
            ("Ramp For 6' Door", "SOR5", "SOR6", None),
            ("Country Dormer", "SOTD", "SOCD", "dormer_country"),
            ("Transom Dormer", "SOTD", "SOTD", "dormer_transom"),
        ]
        response = self.create(Shed.Status.TO_ORDER)
        self.assertEqual(response.status_code, 201, response.content)
        shed = Shed.objects.get(pk=response.json()["shed_id"])
        options = []
        for name, before, after, key in records:
            option = ShedOption.objects.create(name=name, code=before)
            link = shed.option_links.create(option=option, quantity=2, note="Keep note")
            options.append((option, link, after, key))
        migration = import_module(
            "inventory.migrations.0098_correct_confirmed_ebms_codes"
        )
        editor = SimpleNamespace(connection=connection)
        migration.correct_confirmed_codes(apps, editor)
        migration.correct_confirmed_codes(apps, editor)
        for option, link, after, key in options:
            option.refresh_from_db()
            link.refresh_from_db()
            self.assertEqual(option.code, after)
            self.assertEqual(option_mapping(option)[0], key)
            self.assertEqual(link.option_id, option.pk)
            self.assertEqual(link.quantity, 2)
            self.assertEqual(link.note, "Keep note")

    def test_dormer_and_narrow_window_round_trip(self):
        from inventory.designer_import import shed_preview

        ShedOption.objects.create(name="18 x 36", code="SOW1836", is_locatable=True)
        self.config.update(style="classic", dormer="country", trimLevel="newengland")
        self.config["walls"]["left"] = [{"type": "win18x36", "x": 0}]
        response = self.create(Shed.Status.TO_ORDER)
        self.assertEqual(response.status_code, 201, response.content)
        shed = Shed.objects.get(pk=response.json()["shed_id"])
        options = {item["code"]: item for item in shed_preview(shed)["options"]}
        self.assertEqual(options["SOCD"]["quantity"], 1)
        self.assertEqual(
            options["SOCD"]["setting"], {"key": "dormer", "value": "country"}
        )
        self.assertEqual(options["SOW1836"]["designer_type"], "win18x36")

    def test_double_wide_erp_lengths_can_be_saved(self):
        for length in (22, 26):
            self.config.update(style="double-wide-garage", width=24, length=length)
            self.config["walls"]["left"] = [
                {"type": "garage", "x": -6},
                {"type": "garage", "x": 6},
            ]
            response = self.create(Shed.Status.TO_ORDER)
            self.assertEqual(response.status_code, 201, response.content)
            shed = Shed.objects.get(pk=response.json()["shed_id"])
            self.assertEqual(shed.length, str(length))
            self.assertEqual(shed.style, Shed.Style.DOUBLE_WIDE_GARAGE)

    def test_dormer_products_use_the_confirmed_codes(self):
        from inventory.designer_option_mapping import option_mapping

        for code, key in [
            ("SOCD", "dormer_country"),
            ("SOTD", "dormer_transom"),
            ("SOCDD", "dormer_country_doors"),
            ("SOFD", "dormer_frontier"),
            ("SOD", "dormer_reverse_gable"),
        ]:
            option = ShedOption.objects.get(code=code)
            self.assertEqual(option_mapping(option)[0], key)

    def test_vinyl_lap_is_available_on_both_trim_levels(self):
        product = ShedOption.objects.create(name="Vinyl Lap", code="SVOLS")
        for trim in ("signature", "newengland"):
            self.config.update(sidingMaterial="vinyl", siding="lap", trimLevel=trim)
            self.config["colors"]["siding"] = "paint:Khaki"
            response = self.create(Shed.Status.TO_ORDER)
            self.assertEqual(response.status_code, 201, response.content)
            shed = Shed.objects.get(pk=response.json()["shed_id"])
            self.assertFalse(shed.siding_painted)
            self.assertEqual(shed.NED, trim == "newengland")
            self.assertTrue(shed.option_links.filter(option=product).exists())

    def test_dormer_seed_reuses_blank_codes_and_skips_conflicts(self):
        from importlib import import_module
        from types import SimpleNamespace

        from django.apps import apps
        from django.db import connection

        frontier = ShedOption.objects.get(code="SOFD")
        frontier.code = ""
        frontier.default_note = "Preserve me"
        frontier.save()
        reverse_gable = ShedOption.objects.get(code="SOD")
        reverse_gable.code = "LOCAL"
        reverse_gable.save()
        migration = import_module("inventory.migrations.0101_designer_dormers")
        for _ in range(2):
            migration.add_missing_dormers(apps, SimpleNamespace(connection=connection))
        frontier.refresh_from_db()
        reverse_gable.refresh_from_db()
        self.assertEqual(frontier.code, "SOFD")
        self.assertEqual(frontier.default_note, "Preserve me")
        self.assertEqual(reverse_gable.code, "LOCAL")
        self.assertFalse(ShedOption.objects.filter(code="SOD").exists())
        self.assertEqual(ShedOption.objects.filter(code="SOFD").count(), 1)

    def test_eight_foot_door_is_saved_with_its_option_and_floorplan(self):
        door = ShedOption.objects.create(
            name="8' Double Door",
            code="SPOD8",
            is_locatable=True,
            floorplan_width_ft=8,
            floorplan_depth_ft="0.50",
        )
        self.config["walls"]["back"].append({"type": "double8", "x": 0})
        response = self.create(Shed.Status.TO_ORDER)
        self.assertEqual(response.status_code, 201, response.content)
        shed = Shed.objects.get(pk=response.json()["shed_id"])
        self.assertEqual(shed.door_location, Shed.DoorLocation.SIDE)
        self.assertEqual(shed.option_links.get(option=door).quantity, 1)
        self.assertTrue(
            FloorplanPlacement.objects.filter(
                shed=shed, option_assignment__option=door
            ).exists()
        )
        reopened = self.client.get(reverse("designer_open", args=[shed.pk]))
        self.assertEqual(reopened.context["designer_saved_state"], self.config)

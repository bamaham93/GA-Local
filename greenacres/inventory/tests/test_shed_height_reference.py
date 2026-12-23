"""Starting shed heights: stable, traceable, and never over an edited value."""

import importlib
from decimal import Decimal

from delivery.models import LoadRule
from delivery.services.shed_heights import get_height_settings
from delivery.validators import get_shed_planning_height
from django.apps import apps
from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse
from inventory.models import Shed, ShedHeightProfile, ShedOption
from inventory.shed_height_reference import CATALOG_PEAKS, starting_peaks

heights = importlib.import_module("inventory.migrations.0105_starting_shed_heights")
cupolas = importlib.import_module("delivery.migrations.0006_cupolas_ship_loose")


def planned(style, width, **extra):
    shed = Shed.objects.create(
        serial="H", style=style, width=width, length="20", status="toord", **extra
    )
    return shed, round(get_shed_planning_height(shed) * 12)


class StartingHeightTests(TestCase):
    def test_planner_uses_the_recorded_peak_for_every_style_and_width(self):
        for (style, width), inches in starting_peaks().items():
            with self.subTest(style=style, width=width):
                self.assertEqual(planned(style, width)[1], inches)
        for style in ("AGar", "CGar", "DBGar", "DWGar"):
            for width, inches in CATALOG_PEAKS[style].items():
                self.assertEqual(planned(style, width)[1], inches)

    def test_unlisted_heights_keep_their_earlier_value(self):
        for style, width, inches in (
            ("Quak", "12", 130),
            ("stu", "10", 120),
            ("ClassGar", "12", 131),
            ("DWGar", "20", 137),
        ):
            self.assertEqual(planned(style, width)[1], inches)

    def test_edited_heights_are_kept(self):
        ShedHeightProfile.objects.exclude(width=None).delete()
        ShedHeightProfile.objects.filter(style="CC", width=None).update(
            base_height_ft=Decimal("10.05")
        )
        ShedHeightProfile.objects.create(
            style="AFram", width="12", base_height_ft=Decimal("9.09")
        )
        heights.add_heights(apps, None)
        heights.add_heights(apps, None)
        self.assertEqual(planned("CC", "12")[1], 125)
        self.assertEqual(planned("AFram", "12")[1], 117)
        self.assertEqual(planned("DBarn", "12")[1], 129)

    def test_undo_leaves_later_edits(self):
        ShedHeightProfile.objects.filter(style="M", width="8").update(
            base_height_ft=Decimal("9.09")
        )
        heights.remove_heights(apps, None)
        self.assertEqual(
            list(
                ShedHeightProfile.objects.exclude(width=None).values_list(
                    "style", "width"
                )
            ),
            [("M", "8")],
        )

    def test_entered_height_for_one_shed_still_wins(self):
        self.assertEqual(
            planned("DBarn", "12", overall_height_override_inches=127)[1], 127
        )

    def test_cupola_adds_nothing_unless_someone_set_it(self):
        shed, before = planned("DBarn", "12")
        option = ShedOption.objects.create(name="Medium Cupola", code="SOC21")
        shed.option_links.create(option=option)
        self.assertEqual(round(get_shed_planning_height(shed) * 12), before)
        rule = LoadRule.objects.get(slug="shed-height-limit")
        for saved, expected in ((6, 0), (9, 9)):
            rule.config = {**rule.config, "cupola_add_inches": saved}
            rule.save()
            cupolas.stop_counting_cupolas(apps, None)
            self.assertEqual(get_height_settings()["cupola_add_inches"], expected)

    def test_saving_all_widths_says_which_widths_it_does_not_change(self):
        user = User.objects.create_user("boss")
        user.groups.add(Group.objects.create(name="Management"))
        self.client.force_login(user)
        response = self.client.post(
            reverse("update_shed_height_profile"),
            {"style": "DBarn", "width": "", "height_feet": 11, "height_inches": 0},
            follow=True,
        )
        text = " ".join(str(m) for m in response.context["messages"])
        self.assertIn("Widths 6, 8, 10, 12, 14 have their own heights", text)

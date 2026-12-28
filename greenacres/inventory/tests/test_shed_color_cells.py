"""Shed tables name each color on the shade saved in the 3D Designer."""

import re
import uuid

from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from inventory.models import DesignerCreation, Shed
from inventory.shed_colors import color_swatch, saved_shades, text_color
from webtools.models import DesignerColorCatalog

SLATE, LIGHT = "#4b4640", "#d8d8d2"


def make_shed(serial, status, **fields):
    values = {
        "width": "12",
        "length": "20",
        "style": Shed.Style.A_FRAME,
        "siding_color": "BuSla",
        "trim_color": "LGray",
        "roofing_color": "DBla",
        **fields,
    }
    return Shed.objects.create(serial=serial, status=status, **values)


class ShedColorCellTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_user("colors", is_staff=True))
        self.palette = DesignerColorCatalog.objects.create(
            pk=1,
            colors=[
                {"id": "paint:BuSla", "hex": SLATE},
                {"id": "paint:LGray", "hex": LIGHT},
                {"id": "paint:custom", "hex": "#123456"},
            ],
        )

    def cell(self, label, name, shade, ink):
        return (
            f'<td data-label="{label}" class="shed-color-cell" '
            f'style="--shade: {shade}; --ink: {ink}">{name}</td>'
        )

    def test_text_is_readable_on_any_shade(self):
        self.assertEqual(text_color("#ffffff"), "#000000")
        self.assertEqual(text_color("#000000"), "#ffffff")
        self.assertEqual(text_color(SLATE), "#ffffff")
        self.assertEqual(text_color(LIGHT), "#000000")

    def test_every_table_shows_siding_trim_and_roof_together(self):
        for status, page in [
            (Shed.Status.INVENTORY, "home"),
            (Shed.Status.WISH_LIST, "wishlist"),
            (Shed.Status.TO_ORDER, "wishlist"),
            (Shed.Status.ORDERED, "wishlist"),
        ]:
            with self.subTest(status=status):
                shed = make_shed(f"LS-{status}", status)
                html = self.client.get(reverse(page)).content.decode()
                siding = self.cell("Siding", "Burnished Slate", SLATE, "#ffffff")
                trim = self.cell("Trim", "Light Gray", LIGHT, "#000000")
                roof = '<td data-label="Roof" class="shed-color-cell">Dual Black</td>'  # no shade saved
                self.assertRegex(
                    html, r"\s*".join(re.escape(c) for c in (siding, trim, roof))
                )
                self.assertRegex(
                    html, r"<th>Siding</th>\s*<th>Trim</th>\s*<th>Roof</th>"
                )
                shed.delete()

    def test_a_shade_changed_in_the_designer_shows_on_the_next_load(self):
        make_shed("LS-1", Shed.Status.INVENTORY)
        self.palette.colors[0]["hex"] = "#c0ffee"
        self.palette.save()
        html = self.client.get(reverse("home")).content.decode()
        self.assertIn(
            self.cell("Siding", "Burnished Slate", "#c0ffee", "#000000"), html
        )

    def test_custom_uses_the_sheds_own_shade_or_none(self):
        shed = make_shed(
            "LS-2",
            Shed.Status.INVENTORY,
            siding_color="custom",
            siding_custom_paint_name="Mossy <Oak>",
            trim_color="custom",
        )
        swatch = color_swatch(shed, "siding", saved_shades())
        self.assertEqual(swatch["name"], "Custom: Mossy <Oak>")
        self.assertEqual(swatch["background"], "")

        DesignerCreation.objects.create(
            user=User.objects.get(),
            request_id=uuid.uuid4(),
            digest="x",
            shed=shed,
            configuration={"colors": {"siding": "#336633", "trim": "match"}},
        )
        html = self.client.get(reverse("home")).content.decode()
        self.assertIn(
            self.cell("Siding", "Custom: Mossy &lt;Oak&gt;", "#336633", "#ffffff"), html
        )
        self.assertIn(self.cell("Trim", "Custom", "#336633", "#ffffff"), html)

    def test_explorer_serves_the_same_colors(self):
        make_shed("LS-3", Shed.Status.INVENTORY)
        data = self.client.get(reverse("inventory_explorer_data")).json()
        self.assertEqual(
            data["sheds"][0]["swatches"],
            {
                "siding": {
                    "name": "Burnished Slate",
                    "background": SLATE,
                    "text": "#ffffff",
                },
                "trim": {"name": "Light Gray", "background": LIGHT, "text": "#000000"},
                "roof": {"name": "Dual Black", "background": "", "text": ""},
            },
        )
        page = self.client.get(reverse("inventory_explorer")).content.decode()
        self.assertRegex(
            page,
            r"<th>Siding</th>\s*<th>Trim</th>\s*<th>Roof</th>\s*<th>LP Smart Siding",
        )

    def test_a_page_reads_the_palette_once(self):
        for index in range(3):
            for status in ("wl", "toord", "ordd"):
                make_shed(f"LS-{status}{index}", status, siding_color="custom")
        with CaptureQueriesContext(connection) as queries:
            self.client.get(reverse("wishlist"))
        sql = [q["sql"] for q in queries]
        self.assertEqual(sum("designercolorcatalog" in q for q in sql), 1)
        self.assertFalse(
            [q for q in sql if 'FROM "inventory_designercreation"' in q],
            "custom sheds must not each query for their design",
        )

from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from inventory.models import ShadeStructure

User = get_user_model()


class ShadeStructuresPageTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="shadeviewer", password="pw")
        self.client.force_login(self.user)

    def _structure(self, serial: str, order_date=None, kit=False):
        return ShadeStructure.objects.create(
            serial=serial,
            customer_code=f"C-{serial}",
            structure_style="standard",
            shape="rectangular",
            width="10",
            length="12",
            order_date=order_date,
            kit=kit,
        )

    def test_shade_structures_page_renders_table_with_all_structures(self):
        first = self._structure("SHD-001", order_date=date(2025, 1, 10))
        second = self._structure("SHD-002", order_date=date(2025, 2, 10), kit=True)

        response = self.client.get(reverse("shade_structures"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "<table", html=False)
        self.assertContains(response, first.serial)
        self.assertContains(response, second.serial)

    def test_shade_structures_page_uses_expected_sort_order(self):
        oldest = self._structure("SHD-010", order_date=date(2025, 1, 10))
        newest = self._structure("SHD-020", order_date=date(2025, 3, 10))

        response = self.client.get(reverse("shade_structures"))
        structures = list(response.context["structures"])

        self.assertEqual(structures, [newest, oldest])

    def test_kit_row_has_highlight_class(self):
        kit_structure = self._structure("SHD-KIT", order_date=date(2025, 4, 1), kit=True)

        response = self.client.get(reverse("shade_structures"))

        self.assertContains(response, kit_structure.serial)
        self.assertContains(response, 'class="kit-structure-row"')

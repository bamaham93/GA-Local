from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from inventory.models import ShadeStructure

User = get_user_model()


class EditShadeStructurePageTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="shadeeditor", password="pw")
        self.client.force_login(self.user)
        self.structure = ShadeStructure.objects.create(
            serial="CL264003",
            customer_code="GAGA",
            width="12",
            length="16",
            structure_style=ShadeStructure.StructureStyle.PAVILION,
            shape=ShadeStructure.Shape.RECTANGLE,
        )

    def test_edit_page_renders_enhanced_sections_and_fields(self):
        response = self.client.get(
            reverse("edit_shade_structure", kwargs={"structure_id": self.structure.id})
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Shade Structure Overview")
        self.assertContains(response, "Structure Details")
        self.assertContains(response, "Kit Information")
        self.assertContains(response, 'name="store"', html=False)
        self.assertContains(response, 'name="contained_in_shed"', html=False)
        self.assertContains(response, self.structure.serial)

# reports/tests/test_inventory_explorer_dropdowns.py
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from inventory.models import Shed


class InventoryExplorerDropdownTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.user = User.objects.create_user(
            username="tester",
            password="testpass123",
            is_staff=True,
        )

    def setUp(self):
        self.client.force_login(self.user)

    def test_explorer_page_loads(self):
        url = reverse("inventory_explorer")
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)

    def test_dropdowns_include_real_choices_beyond_any(self):
        """
        These assertions will FAIL if the template only renders the default "Any"
        option and does not loop over the model choice lists.
        """
        url = reverse("inventory_explorer")
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)

        html = resp.content.decode("utf-8")

        # Width / Length: check a few representative values
        self.assertIn('<select class="form-select" name="width">', html)
        self.assertIn('value="12"', html)  # Shed.Width.W12

        self.assertIn('<select class="form-select" name="length">', html)
        self.assertIn('value="16"', html)  # Shed.Length.L16

        # Style: check a couple representative styles by stored value
        self.assertIn('<select class="form-select" name="style">', html)
        self.assertIn('value="M"', html)  # Monterey
        self.assertIn('value="DBarn"', html)  # Dutch Barn

        self.assertIn('<select class="form-select" name="lp_smart_siding">', html)
        self.assertIn('value="true"', html)
        self.assertIn('value="false"', html)

        # Colors: check a couple representative color stored values
        self.assertIn('<select class="form-select" name="siding_color">', html)
        self.assertIn('value="Whi"', html)  # White

        self.assertIn('<select class="form-select" name="trim_color">', html)
        self.assertIn('value="Black"', html)  # Black

        # Roofing colors: check a couple representative stored values
        self.assertIn('<select class="form-select" name="roofing_color">', html)
        self.assertIn('value="DBla"', html)  # Dual Black
        self.assertIn('value="CGray"', html)  # Charcoal Gray

        # Door location
        self.assertIn('<select class="form-select" name="door_location">', html)
        self.assertIn('value="gable"', html)
        self.assertIn('value="side"', html)

    def test_dropdowns_match_model_choices_for_width_and_length(self):
        """
        Stronger check (still reasonable): verify that every width/length choice value
        from the model appears in the rendered HTML.
        """
        url = reverse("inventory_explorer")
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode("utf-8")

        for value, _label in Shed.Width.choices:
            self.assertIn(f'value="{value}"', html)

        for value, _label in Shed.Length.choices:
            self.assertIn(f'value="{value}"', html)

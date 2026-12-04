# file: inventory/tests/test_modal_ids.py
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from inventory.forms import ShedOptionFormSet
from inventory.models import Shed

User = get_user_model()


class ModalIDTests(TestCase):
    """Test that modal IDs follow Bootstrap standards and are unique."""

    def setUp(self):
        self.user = User.objects.create_user(username="testuser", password="testpass")
        self.client.force_login(self.user)

    def test_add_shed_modal_id_in_home_page(self):
        """Verify that the addShedModal is present in the home page."""
        resp = self.client.get(reverse("home"))
        self.assertEqual(resp.status_code, 200)
        content = resp.content.decode("utf-8")

        # Check that the modal has the correct ID
        self.assertIn('id="addShedModal"', content)
        self.assertIn('id="addShedModalLabel"', content)
        self.assertIn('data-bs-target="#addShedModal"', content)

        # Ensure old generic IDs are not present
        self.assertNotIn('id="exampleModal"', content)
        self.assertNotIn('id="exampleModalLabel"', content)

    def test_wishlist_add_shed_modal_uses_clear_serial_and_panel_order(self):
        """The wishlist Add Shed modal keeps optional serial entry out of the way."""
        resp = self.client.get(reverse("wishlist"))
        self.assertEqual(resp.status_code, 200)
        content = resp.content.decode("utf-8")

        self.assertIn('id="manualSerialToggle"', content)
        self.assertIn("Enter serial manually", content)
        self.assertIn('id="manualSerialEntry"', content)
        self.assertIn("as-boolean-grid", content)
        self.assertNotIn('<h5 class="mb-2">Options</h5>', content)

        siding_position = content.index("Siding &amp; Colors")
        options_position = content.index("</span>Options")
        schedule_position = content.index("Schedule &amp; Load")
        self.assertLess(siding_position, options_position)
        self.assertLess(options_position, schedule_position)

    def test_wishlist_has_add_shed_button_beside_ordered_count(self):
        """The ordered-shed summary gives users a top-of-table Add Shed action."""
        resp = self.client.get(reverse("wishlist"))
        self.assertEqual(resp.status_code, 200)
        content = resp.content.decode("utf-8")

        ordered_summary_position = content.index(
            '<div class="d-flex flex-wrap align-items-center justify-content-between gap-2 mb-3">'
        )
        add_shed_position = content.index('data-bs-target="#addShedModal"')
        ordered_table_position = content.index('<table class="table table-striped table-hover sortable mobile-card-table">')

        self.assertLess(ordered_summary_position, add_shed_position)
        self.assertLess(add_shed_position, ordered_table_position)
        self.assertIn('id="addShedForm"', content)
        self.assertIn('action="/inventory/wishlist"', content)
        self.assertIn("document.querySelector('.modal .errorlist')", content)

    def test_invalid_wishlist_submission_reopens_modal_with_validation_errors(self):
        prefix = ShedOptionFormSet(instance=Shed()).prefix
        response = self.client.post(
            reverse("wishlist"),
            {
                "serial": "INVALID-SHED",
                "width": "999",
                "length": "16",
                "style": "DBarn",
                "siding_painted": "on",
                "siding_color": "Whi",
                "trim_color": "Black",
                "roofing_color": "DBla",
                "status": "inv",
                f"{prefix}-TOTAL_FORMS": "0",
                f"{prefix}-INITIAL_FORMS": "0",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["show_add_shed_modal"])
        self.assertContains(response, "The shed was not added.")
        self.assertIn("width", response.context["form"].errors)
        self.assertFalse(Shed.objects.filter(serial="INVALID-SHED").exists())

    def test_sell_shed_modal_id_in_shed_table(self):
        """Verify that the sellShedModal uses a descriptive ID and HTMX form post."""
        resp = self.client.get(reverse("home"))
        self.assertEqual(resp.status_code, 200)
        content = resp.content.decode("utf-8")

        # Check that the sell modal has a descriptive ID and client-side normalization
        self.assertIn('id="sellShedModal"', content)
        self.assertIn('id="sellShedModalLabel"', content)
        self.assertIn('oninput="this.value = this.value.toUpperCase();"', content)
        # The form uses HTMX (hx-post is set dynamically by openSellModal).
        self.assertIn('id="sellShedForm"', content)
        self.assertIn('hx-target="#sellShedFormBody"', content)
        self.assertIn('id="soldShedSound"', content)
        self.assertIn("inventory/sounds/cash-register-kaching.mp3", content)
        self.assertIn("soldShedSoundListenerInitialized", content)
        self.assertIn("playSoldShedSound", content)
        self.assertIn("event.target.checkValidity()", content)
        self.assertIn("resetSellModalState", content)
        self.assertIn("hideSellModal", content)
        self.assertIn("bootstrap.Modal.getOrCreateInstance", content)
        self.assertIn("form.setAttribute('hx-post', '')", content)

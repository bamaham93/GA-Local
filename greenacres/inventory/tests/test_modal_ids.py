# file: inventory/tests/test_modal_ids.py
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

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

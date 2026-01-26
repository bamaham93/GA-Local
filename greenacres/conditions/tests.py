# file: conditions/tests.py
from django.contrib.auth import get_user_model
from django.test import TestCase

User = get_user_model()


class ConditionsModalIDTests(TestCase):
    """Test that conditions page modal IDs follow Bootstrap standards."""

    def setUp(self):
        self.user = User.objects.create_user(username="testuser", password="testpass")
        self.client.force_login(self.user)

    def test_weather_service_modal_id(self):
        """Verify that the weatherServiceModal is present with correct ID."""
        resp = self.client.get("/conditions/")
        self.assertEqual(resp.status_code, 200)
        content = resp.content.decode("utf-8")
        
        # Check that the modal has the correct ID
        self.assertIn('id="weatherServiceModal"', content)
        self.assertIn('id="weatherServiceModalLabel"', content)
        self.assertIn('data-bs-target="#weatherServiceModal"', content)
        
        # Ensure old generic IDs are not present
        self.assertNotIn('id="exampleModal"', content)
        self.assertNotIn('id="exampleModalLabel"', content)

    def test_road_conditions_modal_id(self):
        """Verify that the roadConditionsModal is present with correct ID."""
        resp = self.client.get("/conditions/")
        self.assertEqual(resp.status_code, 200)
        content = resp.content.decode("utf-8")
        
        # Check that the modal has the correct ID
        self.assertIn('id="roadConditionsModal"', content)
        self.assertIn('id="roadConditionsModalLabel"', content)
        self.assertIn('data-bs-target="#roadConditionsModal"', content)
        
        # Ensure old generic IDs are not present
        self.assertNotIn('id="exampleModal2"', content)
        self.assertNotIn('id="exampleModalLabel2"', content)

    def test_all_modal_ids_are_unique(self):
        """Verify that all modal IDs on the conditions page are unique."""
        resp = self.client.get("/conditions/")
        self.assertEqual(resp.status_code, 200)
        content = resp.content.decode("utf-8")
        
        # Both modals should be present
        self.assertIn('id="weatherServiceModal"', content)
        self.assertIn('id="roadConditionsModal"', content)
        
        # IDs should only appear once each
        self.assertEqual(content.count('id="weatherServiceModal"'), 1)
        self.assertEqual(content.count('id="roadConditionsModal"'), 1)


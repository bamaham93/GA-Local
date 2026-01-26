# webtools/tests/test_management_commands.py

from io import StringIO
from unittest.mock import patch

from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase


class UpdateWebsiteListingsCommandTest(TestCase):
    """Test the update_website_listings management command."""

    def setUp(self):
        """Clear cache before each test."""
        cache.clear()

    def tearDown(self):
        """Clear cache after each test."""
        cache.clear()

    @patch("webtools.management.commands.update_website_listings.get_website_listings")
    def test_command_updates_cache(self, mock_get_listings):
        """Test that the command successfully updates the cache."""
        # Mock the scraping response
        mock_data = {
            "standard": [
                {"serial": "LS001", "description": "Test Shed 1"},
                {"serial": "LS002", "description": "Test Shed 2"},
            ],
            "clearance": [
                {"serial": "CL001", "title": "Clearance Shed 1"},
            ],
        }
        mock_get_listings.return_value = mock_data

        # Run the command
        out = StringIO()
        call_command("update_website_listings", stdout=out)

        # Verify cache was updated
        cached_data = cache.get("website_data")
        self.assertIsNotNone(cached_data)
        self.assertEqual(cached_data["standard"], mock_data["standard"])
        self.assertEqual(cached_data["clearance"], mock_data["clearance"])

        # Verify output message
        output = out.getvalue()
        self.assertIn("Successfully updated cache", output)
        self.assertIn("2 standard sheds", output)
        self.assertIn("1 clearance sheds", output)

    @patch("webtools.management.commands.update_website_listings.get_website_listings")
    def test_command_with_custom_timeout(self, mock_get_listings):
        """Test that the command respects custom timeout parameter."""
        mock_data = {"standard": [], "clearance": []}
        mock_get_listings.return_value = mock_data

        # Run with custom timeout
        call_command("update_website_listings", timeout=600)

        # Verify cache was set (we can't directly test timeout, but command should succeed)
        cached_data = cache.get("website_data")
        self.assertIsNotNone(cached_data)

    @patch("webtools.management.commands.update_website_listings.get_website_listings")
    def test_command_handles_errors(self, mock_get_listings):
        """Test that the command handles errors gracefully."""
        # Mock a failure
        mock_get_listings.side_effect = Exception("Network error")

        # Run the command and expect it to raise
        out = StringIO()
        err = StringIO()
        with self.assertRaises(Exception):
            call_command("update_website_listings", stdout=out, stderr=err)

        # Verify error message
        output = out.getvalue()
        self.assertIn("Failed to update website listings", output)

    @patch("webtools.management.commands.update_website_listings.get_website_listings")
    def test_command_with_empty_results(self, mock_get_listings):
        """Test command handles empty scraping results."""
        mock_data = {"standard": [], "clearance": []}
        mock_get_listings.return_value = mock_data

        out = StringIO()
        call_command("update_website_listings", stdout=out)

        # Should still cache the empty results
        cached_data = cache.get("website_data")
        self.assertIsNotNone(cached_data)
        self.assertEqual(cached_data["standard"], [])
        self.assertEqual(cached_data["clearance"], [])

        output = out.getvalue()
        self.assertIn("0 standard sheds", output)
        self.assertIn("0 clearance sheds", output)

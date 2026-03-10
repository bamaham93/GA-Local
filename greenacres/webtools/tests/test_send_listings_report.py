# webtools/tests/test_send_listings_report.py

from datetime import datetime
from io import StringIO
from unittest.mock import Mock, patch

from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings


class SendListingsReportCommandTest(TestCase):
    """Test the send_listings_report management command."""

    def setUp(self):
        """Clear cache before each test."""
        cache.clear()

    def tearDown(self):
        """Clear cache after each test."""
        cache.clear()

    @patch("webtools.management.commands.send_listings_report.datetime")
    @patch("webtools.management.commands.send_listings_report.get_website_listings")
    @patch("webtools.management.commands.send_listings_report.get_inventory")
    @patch("django.core.mail.EmailMultiAlternatives.send")
    def test_command_sends_email_on_sunday(
        self, mock_send, mock_inventory, mock_get_listings, mock_datetime
    ):
        """Test that the command sends email on Sunday."""
        # Mock Sunday
        mock_now = Mock()
        mock_now.weekday.return_value = 6  # Sunday
        mock_now.strftime.side_effect = lambda fmt: {
            "%B %d, %Y at %I:%M %p": "March 10, 2026 at 02:05 AM",
            "%B %d, %Y": "March 10, 2026",
            "%A": "Sunday",
        }.get(fmt, "2026")
        mock_now.year = 2026
        mock_datetime.now.return_value = mock_now

        # Mock data
        mock_get_listings.return_value = {
            "standard": [
                {"serial": "LS001", "description": "Test Shed 1"},
                {"serial": "LS002", "description": "Test Shed 2"},
            ],
            "clearance": [],
        }

        mock_shed1 = Mock()
        mock_shed1.serial = "LS003"
        mock_shed2 = Mock()
        mock_shed2.serial = "LS004"
        mock_inventory_qs = Mock()
        mock_inventory_qs.count.return_value = 2
        mock_inventory_qs.__iter__ = Mock(return_value=iter([mock_shed1, mock_shed2]))
        mock_inventory.return_value = mock_inventory_qs

        # Mock SerialAlias
        with patch("webtools.management.commands.send_listings_report.SerialAlias"):
            # Run the command
            out = StringIO()
            call_command("send_listings_report", stdout=out)

            # Verify email was sent
            mock_send.assert_called_once()

            # Verify output
            output = out.getvalue()
            self.assertIn("Email sent", output)

    @patch("webtools.management.commands.send_listings_report.datetime")
    def test_command_skips_on_non_sunday(self, mock_datetime):
        """Test that the command skips sending on non-Sunday."""
        # Mock Monday
        mock_now = Mock()
        mock_now.weekday.return_value = 0  # Monday
        mock_now.strftime.return_value = "Monday"
        mock_datetime.now.return_value = mock_now

        out = StringIO()
        call_command("send_listings_report", stdout=out)

        output = out.getvalue()
        self.assertIn("Skipping email", output)
        self.assertIn("not Sunday", output)

    @patch("webtools.management.commands.send_listings_report.datetime")
    @patch("webtools.management.commands.send_listings_report.get_website_listings")
    @patch("webtools.management.commands.send_listings_report.get_inventory")
    @patch("django.core.mail.EmailMultiAlternatives.send")
    def test_command_force_flag_sends_on_any_day(
        self, mock_send, mock_inventory, mock_get_listings, mock_datetime
    ):
        """Test that --force flag sends email on any day."""
        # Mock Monday
        mock_now = Mock()
        mock_now.weekday.return_value = 0  # Monday
        mock_now.strftime.side_effect = lambda fmt: {
            "%B %d, %Y at %I:%M %p": "March 10, 2026 at 10:00 AM",
            "%B %d, %Y": "March 10, 2026",
            "%A": "Monday",
        }.get(fmt, "2026")
        mock_now.year = 2026
        mock_datetime.now.return_value = mock_now

        # Mock data
        mock_get_listings.return_value = {"standard": [], "clearance": []}
        mock_inventory_qs = Mock()
        mock_inventory_qs.count.return_value = 0
        mock_inventory_qs.__iter__ = Mock(return_value=iter([]))
        mock_inventory.return_value = mock_inventory_qs

        with patch("webtools.management.commands.send_listings_report.SerialAlias"):
            out = StringIO()
            call_command("send_listings_report", "--force", stdout=out)

            # Should send email despite being Monday
            mock_send.assert_called_once()
            output = out.getvalue()
            self.assertIn("Email sent", output)

    @patch("webtools.management.commands.send_listings_report.datetime")
    @patch("webtools.management.commands.send_listings_report.get_website_listings")
    @patch("django.core.mail.EmailMultiAlternatives.send")
    def test_command_handles_errors(self, mock_send, mock_get_listings, mock_datetime):
        """Test that the command handles errors gracefully."""
        # Mock Sunday
        mock_now = Mock()
        mock_now.weekday.return_value = 6
        mock_now.strftime.return_value = "Sunday"
        mock_datetime.now.return_value = mock_now

        # Mock failure
        mock_get_listings.side_effect = Exception("Network error")

        out = StringIO()
        with self.assertRaises(Exception):
            call_command("send_listings_report", stdout=out)

        output = out.getvalue()
        self.assertIn("Failed to send listings report", output)

    @override_settings(SHED_NOTIFICATION_EMAIL="test@example.com")
    @patch("webtools.management.commands.send_listings_report.datetime")
    @patch("webtools.management.commands.send_listings_report.get_website_listings")
    @patch("webtools.management.commands.send_listings_report.get_inventory")
    @patch("webtools.management.commands.send_listings_report.EmailMultiAlternatives")
    def test_email_uses_correct_recipient(
        self, mock_email_class, mock_inventory, mock_get_listings, mock_datetime
    ):
        """Test that email is sent to the configured recipient."""
        # Mock Sunday
        mock_now = Mock()
        mock_now.weekday.return_value = 6
        mock_now.strftime.side_effect = lambda fmt: {
            "%B %d, %Y at %I:%M %p": "March 10, 2026 at 02:05 AM",
            "%B %d, %Y": "March 10, 2026",
        }.get(fmt, "2026")
        mock_now.year = 2026
        mock_datetime.now.return_value = mock_now

        # Mock data
        mock_get_listings.return_value = {"standard": [], "clearance": []}
        mock_inventory_qs = Mock()
        mock_inventory_qs.count.return_value = 0
        mock_inventory_qs.__iter__ = Mock(return_value=iter([]))
        mock_inventory.return_value = mock_inventory_qs

        mock_msg = Mock()
        mock_email_class.return_value = mock_msg

        with patch("webtools.management.commands.send_listings_report.SerialAlias"):
            call_command("send_listings_report", stdout=StringIO())

            # Verify email was created with correct recipient
            mock_email_class.assert_called_once()
            call_kwargs = mock_email_class.call_args[1]
            self.assertEqual(call_kwargs["to"], ["test@example.com"])
            self.assertIn("Weekly Inventory Report", call_kwargs["subject"])
            mock_msg.send.assert_called_once()

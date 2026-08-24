# webtools/tests/test_send_listings_report.py

from io import StringIO
from unittest.mock import Mock, patch
from urllib.parse import quote_plus

from django.conf import settings
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase

from webtools.management.commands.send_listings_report import (
    build_listings_report_gmail_url,
)
from webtools.models import SerialAlias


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
    def test_command_outputs_gmail_url_on_sunday(
        self, mock_inventory, mock_get_listings, mock_datetime
    ):
        """Test that the command outputs a Gmail URL on Sunday."""
        # Mock Sunday
        mock_now = Mock()
        mock_now.weekday.return_value = 6  # Sunday
        mock_now.strftime.side_effect = lambda fmt: {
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
            out = StringIO()
            call_command("send_listings_report", stdout=out)

            output = out.getvalue()
            self.assertIn("mail.google.com", output)
            self.assertIn("Report ready", output)

    @patch("webtools.management.commands.send_listings_report.datetime")
    def test_command_skips_on_non_sunday(self, mock_datetime):
        """Test that the command skips on non-Sunday."""
        # Mock Monday
        mock_now = Mock()
        mock_now.weekday.return_value = 0  # Monday
        mock_now.strftime.return_value = "Monday"
        mock_datetime.now.return_value = mock_now

        out = StringIO()
        call_command("send_listings_report", stdout=out)

        output = out.getvalue()
        self.assertIn("Skipping report", output)
        self.assertIn("not Sunday", output)

    @patch("webtools.management.commands.send_listings_report.datetime")
    @patch("webtools.management.commands.send_listings_report.get_website_listings")
    @patch("webtools.management.commands.send_listings_report.get_inventory")
    def test_command_force_flag_outputs_on_any_day(
        self, mock_inventory, mock_get_listings, mock_datetime
    ):
        """Test that --force flag outputs a Gmail URL on any day."""
        # Mock Monday
        mock_now = Mock()
        mock_now.weekday.return_value = 0  # Monday
        mock_now.strftime.side_effect = lambda fmt: {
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

            output = out.getvalue()
            self.assertIn("mail.google.com", output)

    @patch("webtools.management.commands.send_listings_report.datetime")
    @patch("webtools.management.commands.send_listings_report.get_website_listings")
    @patch("webtools.management.commands.send_listings_report.get_inventory")
    def test_command_counts_clearance_alias_as_website_listed(
        self, mock_inventory, mock_get_listings, mock_datetime
    ):
        mock_now = Mock()
        mock_now.weekday.return_value = 0
        mock_now.strftime.side_effect = lambda fmt: {
            "%B %d, %Y": "March 10, 2026",
            "%A": "Monday",
        }.get(fmt, "2026")
        mock_datetime.now.return_value = mock_now

        SerialAlias.objects.create(
            photo_serial="W123", actual_serial="LS123", active=True
        )
        mock_get_listings.return_value = {
            "standard": [],
            "clearance": [{"serial": "W123", "title": "Alias Clearance Shed"}],
        }
        mock_shed = Mock()
        mock_shed.serial = "LS123"
        mock_inventory_qs = Mock()
        mock_inventory_qs.count.return_value = 1
        mock_inventory_qs.__iter__ = Mock(return_value=iter([mock_shed]))
        mock_inventory.return_value = mock_inventory_qs

        out = StringIO()
        call_command("send_listings_report", "--force", stdout=out)

        output = out.getvalue()
        self.assertIn("Report ready: 0 web-only, 0 inventory-only sheds", output)

    @patch("webtools.management.commands.send_listings_report.datetime")
    @patch("webtools.management.commands.send_listings_report.get_website_listings")
    def test_command_handles_errors(self, mock_get_listings, mock_datetime):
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
        self.assertIn("Failed to generate listings report", output)


class BuildListingsReportGmailUrlTest(TestCase):
    """Test the build_listings_report_gmail_url helper."""

    def test_url_contains_gmail_base(self):
        url = build_listings_report_gmail_url(
            web_only=[],
            inventory_only=[],
            website_count=0,
            inventory_count=0,
            timestamp="March 10, 2026",
        )
        self.assertIn("https://mail.google.com/mail/", url)

    def test_url_contains_recipient(self):
        url = build_listings_report_gmail_url(
            web_only=[],
            inventory_only=[],
            website_count=0,
            inventory_count=0,
            timestamp="March 10, 2026",
        )
        self.assertIn(quote_plus(settings.SHED_NOTIFICATION_EMAIL), url)

    def test_url_contains_subject(self):
        url = build_listings_report_gmail_url(
            web_only=[],
            inventory_only=[],
            website_count=0,
            inventory_count=0,
            timestamp="March 10, 2026",
        )
        self.assertIn("Weekly+Inventory+Report", url)

    def test_url_body_includes_shed_serials(self):
        web_only = [{"serial": "WEB001", "description": "Test"}]
        mock_shed = Mock()
        mock_shed.serial = "INV001"
        url = build_listings_report_gmail_url(
            web_only=web_only,
            inventory_only=[mock_shed],
            website_count=1,
            inventory_count=1,
            timestamp="March 10, 2026",
        )
        self.assertIn("WEB001", url)
        self.assertIn("INV001", url)

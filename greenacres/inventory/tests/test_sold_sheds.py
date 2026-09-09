# file: inventory/tests/test_sold_sheds.py
"""Tests for sold sheds reporting functionality."""

from datetime import date

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.utils import timezone
from inventory.models import Shed, ShedStatusLog

User = get_user_model()


class SoldShedsViewTests(TestCase):
    """Test cases for the inventory/sold_sheds view."""

    def setUp(self):
        """Set up test data."""
        self.user = User.objects.create_user(username="test_user", password="testpass")
        self.client = Client()
        self.client.force_login(self.user)

        # Create sold sheds with various configurations
        # Sold shed with customer code and pickup date
        self.sold1 = Shed.objects.create(
            serial="SOLD001",
            width="10",
            length="12",
            style="M",
            status=Shed.Status.SOLD,
            customer_code="CUST001",
            pickup_date=date(2024, 6, 15),
        )

        # Sold shed without pickup date
        self.sold2 = Shed.objects.create(
            serial="SOLD002",
            width="12",
            length="16",
            style="CC",
            status=Shed.Status.SOLD,
            customer_code="CUST002",
        )

        # Sold shed without customer code (edge case)
        self.sold3 = Shed.objects.create(
            serial="SOLD003",
            width="8",
            length="10",
            style="Prov",
            status=Shed.Status.SOLD,
            pickup_date=date(2024, 3, 20),
        )

        # Kit shed that's sold
        self.sold_kit = Shed.objects.create(
            serial="KITX001",
            width="10",
            length="12",
            style="M",
            status=Shed.Status.SOLD,
            customer_code="CUST003",
            kit_width="10",
            kit_length="12",
        )

        # Non-sold sheds (should not appear)
        self.inv_shed = Shed.objects.create(
            serial="INV001",
            width="12",
            length="16",
            style="DBarn",
            status=Shed.Status.INVENTORY,
            customer_code="SHOULD_NOT_APPEAR",
        )

        self.ordered_shed = Shed.objects.create(
            serial="ORD001",
            width="10",
            length="12",
            style="M",
            status=Shed.Status.ORDERED,
        )

    def test_sold_sheds_view_returns_200(self):
        """Test that the sold_sheds view returns successfully."""
        response = self.client.get("/inventory/sold_sheds")
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "inventory/sold_sheds.html")

    def test_sold_sheds_view_context_contains_sheds(self):
        """Test that the view context contains a 'sheds' queryset."""
        response = self.client.get("/inventory/sold_sheds")
        self.assertIn("sheds", response.context)

    def test_only_sold_sheds_are_included(self):
        """Test that only sheds with status=SOLD are shown."""
        response = self.client.get("/inventory/sold_sheds")
        sheds = response.context["sheds"]

        # Count sold sheds
        sold_serials = [shed.serial for shed in sheds]
        self.assertEqual(len(sold_serials), 4)  # SOLD001, SOLD002, SOLD003, KITX001

        # Verify all sold sheds are present
        self.assertIn("SOLD001", sold_serials)
        self.assertIn("SOLD002", sold_serials)
        self.assertIn("SOLD003", sold_serials)
        self.assertIn("KITX001", sold_serials)

        # Verify non-sold sheds are NOT present
        self.assertNotIn("INV001", sold_serials)
        self.assertNotIn("ORD001", sold_serials)

    def test_sold_sheds_display_customer_code(self):
        """Test that customer codes are properly displayed."""
        response = self.client.get("/inventory/sold_sheds")
        html = response.content.decode("utf-8")

        # Check that customer codes appear in the HTML
        self.assertIn("CUST001", html)
        self.assertIn("CUST002", html)
        self.assertIn("CUST003", html)

    def test_sold_sheds_display_sold_status_change_date(self):
        """Sold date comes from the status-change audit log."""
        audited_sold = Shed.objects.create(
            serial="AUDIT001",
            width="10",
            length="12",
            style="M",
            status=Shed.Status.INVENTORY,
            customer_code="AUD001",
        )
        audited_sold.status = Shed.Status.SOLD
        audited_sold._status_changed_by = self.user
        audited_sold.save()

        log = ShedStatusLog.objects.get(
            shed=audited_sold,
            new_status=Shed.Status.SOLD,
        )
        expected_date = timezone.localtime(log.timestamp).date().isoformat()

        response = self.client.get("/inventory/sold_sheds")

        self.assertContains(response, "Sold Date")
        self.assertContains(response, "AUDIT001")
        self.assertContains(response, expected_date)

    def test_sold_sheds_display_missing_sold_status_change_date(self):
        """Older sold rows without audit history get an explicit fallback."""
        response = self.client.get("/inventory/sold_sheds")

        self.assertContains(response, "Not recorded")

    def test_sold_sheds_handles_missing_customer_code(self):
        """Test that sheds without customer codes are still displayed."""
        response = self.client.get("/inventory/sold_sheds")
        html = response.content.decode("utf-8")

        # SOLD003 has no customer code but should still appear
        self.assertIn("SOLD003", html)

    def test_kit_sheds_are_highlighted(self):
        """Test that kit sheds have the appropriate styling class."""
        response = self.client.get("/inventory/sold_sheds")
        html = response.content.decode("utf-8")

        # Kit shed should be present
        self.assertIn("KITX001", html)
        # Check for kit-shed-row class in the HTML
        # This verifies the template logic: {% if shed.is_kit %} class="kit-shed-row"
        self.assertIn("kit-shed-row", html)

    def test_sold_sheds_queryset_prefetches_options(self):
        """Test that the queryset prefetches related options to avoid N+1 queries."""
        response = self.client.get("/inventory/sold_sheds")
        sheds = response.context["sheds"]

        # Verify that options are prefetched
        # This checks that the prefetch_related("options") is working
        with self.assertNumQueries(0):
            # Accessing options should not trigger additional queries
            for shed in sheds:
                list(shed.options.all())

    def test_all_sold_statuses_are_included(self):
        """Test that all variations of sold status are properly handled."""
        response = self.client.get("/inventory/sold_sheds")
        sheds = response.context["sheds"]

        # Verify all sheds have sold status
        for shed in sheds:
            self.assertEqual(shed.status, Shed.Status.SOLD)


class SoldShedsSortingTests(TestCase):
    """Test cases for sold sheds ordering and edge cases."""

    def setUp(self):
        """Set up test data."""
        self.user = User.objects.create_user(username="test_user", password="testpass")
        self.client = Client()
        self.client.force_login(self.user)

        # Create sheds with varying pickup dates
        self.sold_recent = Shed.objects.create(
            serial="RECENT",
            width="10",
            length="12",
            style="M",
            status=Shed.Status.SOLD,
            pickup_date=date(2024, 12, 1),
        )

        self.sold_older = Shed.objects.create(
            serial="OLDER",
            width="10",
            length="12",
            style="M",
            status=Shed.Status.SOLD,
            pickup_date=date(2023, 1, 15),
        )

        self.sold_no_date = Shed.objects.create(
            serial="NODATE",
            width="10",
            length="12",
            style="M",
            status=Shed.Status.SOLD,
        )

    def test_sold_sheds_include_null_pickup_dates(self):
        """Test that sheds with NULL pickup_date are still included."""
        response = self.client.get("/inventory/sold_sheds")
        sheds = response.context["sheds"]
        serials = [shed.serial for shed in sheds]

        # Shed with no pickup date should still be included
        self.assertIn("NODATE", serials)

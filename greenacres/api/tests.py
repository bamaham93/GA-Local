"""
Tests for the GA-Local REST API.

These tests verify API endpoints, authentication, permissions, and data serialization.
"""

from datetime import date

from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from inventory.models import TruckLoad, Shed
from schedule.models import CalendarEvent
from leadtime.models import LeadTime
from todo.models import CashAudit
from webtools.models import SerialAlias


class APIAuthenticationTestCase(TestCase):
    """Test API authentication."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username="testuser", password="testpass123"
        )

    def test_obtain_token(self):
        """Test obtaining an authentication token."""
        response = self.client.post(
            "/api/auth/token/",
            {"username": "testuser", "password": "testpass123"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("token", response.data)

    def test_obtain_token_invalid_credentials(self):
        """Test obtaining token with invalid credentials."""
        response = self.client.post(
            "/api/auth/token/",
            {"username": "testuser", "password": "wrongpass"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)


class TruckLoadAPITestCase(TestCase):
    """Test TruckLoad API endpoints."""

    def setUp(self):
        self.client = APIClient()
        self.truckload = TruckLoad.objects.create(
            year=2025, load_number=1, pickup_date=date(2025, 1, 15)
        )

    def test_list_truckloads(self):
        """Test listing all truckloads."""
        response = self.client.get("/api/truckloads/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["year"], 2025)

    def test_get_truckload_detail(self):
        """Test retrieving a single truckload."""
        response = self.client.get(f"/api/truckloads/{self.truckload.id}/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["year"], 2025)
        self.assertEqual(response.data["load_number"], 1)

    def test_truckload_shed_count(self):
        """Test that shed_count is calculated correctly."""
        # Create some sheds for this truckload
        Shed.objects.create(
            serial="TEST-001",
            width="12",
            length="20",
            style="M",
            status="inv",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Brown",
            roofing_color="DBla",
            load=self.truckload,
        )
        Shed.objects.create(
            serial="TEST-002",
            width="12",
            length="20",
            style="M",
            status="inv",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Brown",
            roofing_color="DBla",
            load=self.truckload,
        )

        response = self.client.get(f"/api/truckloads/{self.truckload.id}/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["shed_count"], 2)

    def test_truckload_sheds_action(self):
        """Test the custom sheds action on truckload."""
        Shed.objects.create(
            serial="TEST-001",
            width="12",
            length="20",
            style="M",
            status="inv",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Brown",
            roofing_color="DBla",
            load=self.truckload,
        )

        response = self.client.get(f"/api/truckloads/{self.truckload.id}/sheds/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["serial"], "TEST-001")


class ShedAPITestCase(TestCase):
    """Test Shed API endpoints."""

    def setUp(self):
        self.client = APIClient()
        self.truckload = TruckLoad.objects.create(
            year=2025, load_number=1, pickup_date=date(2025, 1, 15)
        )
        self.shed = Shed.objects.create(
            serial="TEST-001",
            width="12",
            length="20",
            style="M",
            status="inv",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Brown",
            roofing_color="DBla",
            load=self.truckload,
        )

    def test_list_sheds(self):
        """Test listing all sheds."""
        response = self.client.get("/api/sheds/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)

    def test_get_shed_detail(self):
        """Test retrieving a single shed."""
        response = self.client.get(f"/api/sheds/{self.shed.id}/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["serial"], "TEST-001")
        self.assertIn("load", response.data)

    def test_filter_sheds_by_status(self):
        """Test filtering sheds by status."""
        response = self.client.get("/api/sheds/?status=inv")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)

        response = self.client.get("/api/sheds/?status=sold")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 0)

    def test_search_sheds(self):
        """Test searching sheds by serial."""
        response = self.client.get("/api/sheds/?search=TEST-001")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)

        response = self.client.get("/api/sheds/?search=NOTFOUND")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 0)


class CalendarEventAPITestCase(TestCase):
    """Test CalendarEvent API endpoints."""

    def setUp(self):
        self.client = APIClient()
        self.truckload = TruckLoad.objects.create(
            year=2025, load_number=1, pickup_date=date(2025, 1, 15)
        )
        # The signal will auto-create a LOAD_PICKUP event, so we don't need to create one manually

    def test_list_events(self):
        """Test listing all calendar events."""
        response = self.client.get("/api/events/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        # We'll have 1 event auto-created by signal
        self.assertGreaterEqual(response.data["count"], 1)

    def test_filter_events_by_kind(self):
        """Test filtering events by kind."""
        response = self.client.get("/api/events/?kind=LOAD_PICKUP")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(response.data["count"], 1)


class LeadTimeAPITestCase(TestCase):
    """Test LeadTime API endpoints."""

    def setUp(self):
        self.client = APIClient()
        self.leadtime = LeadTime.objects.create(
            vendor="COULAN",
            product_line="Gable Sheds",
            leadtime_units="wks",
            lead_time="8",
        )

    def test_list_leadtimes(self):
        """Test listing all lead times."""
        response = self.client.get("/api/leadtimes/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)


class CashAuditAPITestCase(TestCase):
    """Test CashAudit API endpoints (authentication required)."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username="testuser", password="testpass123"
        )
        self.token = Token.objects.create(user=self.user)
        self.cashaudit = CashAudit.objects.create(
            user=self.user,
            counts={"$1": 10},
            subtotals={"$1": 10},
            total=10.00,
            ebms_balance=10.00,
            difference=0.00,
        )

    def test_list_cashaudits_unauthenticated(self):
        """Test that unauthenticated users cannot access cash audits."""
        response = self.client.get("/api/cashaudits/")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_list_cashaudits_authenticated(self):
        """Test that authenticated users can access cash audits."""
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.token.key}")
        response = self.client.get("/api/cashaudits/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)


class SerialAliasAPITestCase(TestCase):
    """Test SerialAlias API endpoints."""

    def setUp(self):
        self.client = APIClient()
        self.alias = SerialAlias.objects.create(
            photo_serial="OLD-123", actual_serial="NEW-456"
        )

    def test_list_serialaliases(self):
        """Test listing all serial aliases."""
        response = self.client.get("/api/serialaliases/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)


class APIPaginationTestCase(TestCase):
    """Test API pagination."""

    def setUp(self):
        self.client = APIClient()
        # Create 60 truckloads to test pagination (default page size is 50)
        for i in range(60):
            TruckLoad.objects.create(year=2025, load_number=i + 1)

    def test_pagination(self):
        """Test that pagination works correctly."""
        # First page should have 50 items
        response = self.client.get("/api/truckloads/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 60)
        self.assertEqual(len(response.data["results"]), 50)
        self.assertIsNotNone(response.data["next"])
        self.assertIsNone(response.data["previous"])

        # Second page should have 10 items
        response = self.client.get("/api/truckloads/?page=2")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["results"]), 10)
        self.assertIsNone(response.data["next"])
        self.assertIsNotNone(response.data["previous"])


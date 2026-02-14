"""
Tests for the GA-Local REST API.

These tests verify API endpoints, authentication, permissions, and data serialization.
"""

from datetime import date, timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from inventory.models import TruckLoad, Shed, ShedOption, ShedOptionAssignment
from schedule.models import CalendarEvent
from leadtime.models import LeadTime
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
        # Use a recent date (within last month)
        recent_date = date.today() - timedelta(days=30)
        self.truckload = TruckLoad.objects.create(
            year=date.today().year, 
            load_number=1, 
            pickup_date=recent_date
        )

    def test_list_truckloads(self):
        """Test listing all truckloads."""
        response = self.client.get("/api/truckloads/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["year"], date.today().year)

    def test_get_truckload_detail(self):
        """Test retrieving a single truckload."""
        response = self.client.get(f"/api/truckloads/{self.truckload.id}/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["year"], date.today().year)
        self.assertEqual(response.data["load_number"], 1)

    def test_truckload_old_data_filtered(self):
        """Test that truckloads older than 6 months are filtered out."""
        # Create an old truckload (8 months ago)
        eight_months_ago = date.today() - timedelta(days=240)
        old_truckload = TruckLoad.objects.create(
            year=eight_months_ago.year, 
            load_number=99, 
            pickup_date=eight_months_ago
        )
        
        response = self.client.get("/api/truckloads/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        # Should only return the recent truckload, not the old one
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["year"], date.today().year)

    def test_truckload_recent_data_included(self):
        """Test that truckloads within 6 months are included."""
        # Create a recent truckload (2 months ago)
        two_months_ago = date.today() - timedelta(days=60)
        recent_truckload = TruckLoad.objects.create(
            year=date.today().year, 
            load_number=2, 
            pickup_date=two_months_ago
        )
        
        response = self.client.get("/api/truckloads/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        # Should return both recent truckloads
        self.assertEqual(response.data["count"], 2)

    def test_truckload_include_old_parameter(self):
        """Test that include_old=true parameter returns all data including old."""
        # Create an old truckload (8 months ago)
        eight_months_ago = date.today() - timedelta(days=240)
        old_truckload = TruckLoad.objects.create(
            year=eight_months_ago.year, 
            load_number=99, 
            pickup_date=eight_months_ago
        )
        
        # Without parameter, should filter out old data
        response = self.client.get("/api/truckloads/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)
        
        # With include_old=true, should return all data
        response = self.client.get("/api/truckloads/?include_old=true")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 2)
        
        # With include_old=false, should filter out old data
        response = self.client.get("/api/truckloads/?include_old=false")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)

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
        # Use a recent date
        recent_date = date.today() - timedelta(days=30)
        self.truckload = TruckLoad.objects.create(
            year=date.today().year, 
            load_number=1, 
            pickup_date=recent_date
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
            order_date=recent_date,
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

    def test_shed_old_data_filtered(self):
        """Test that sheds older than 6 months are filtered out."""
        # Create an old shed (8 months ago)
        eight_months_ago = date.today() - timedelta(days=240)
        old_shed = Shed.objects.create(
            serial="OLD-001",
            width="12",
            length="20",
            style="M",
            status="inv",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Brown",
            roofing_color="DBla",
            order_date=eight_months_ago,
        )
        
        response = self.client.get("/api/sheds/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        # Should only return the recent shed, not the old one
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["serial"], "TEST-001")

    def test_shed_recent_data_included(self):
        """Test that sheds within 6 months are included."""
        # Create a recent shed (2 months ago)
        two_months_ago = date.today() - timedelta(days=60)
        recent_shed = Shed.objects.create(
            serial="RECENT-001",
            width="12",
            length="20",
            style="M",
            status="inv",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Brown",
            roofing_color="DBla",
            order_date=two_months_ago,
        )
        
        response = self.client.get("/api/sheds/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        # Should return both recent sheds
        self.assertEqual(response.data["count"], 2)

    def test_shed_include_old_parameter(self):
        """Test that include_old=true parameter returns all data including old."""
        # Create an old shed (8 months ago)
        eight_months_ago = date.today() - timedelta(days=240)
        old_shed = Shed.objects.create(
            serial="VERYOLD-001",
            width="12",
            length="20",
            style="M",
            status="sold",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Brown",
            roofing_color="DBla",
            order_date=eight_months_ago,
        )
        
        # Without parameter, should filter out old data
        response = self.client.get("/api/sheds/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)
        
        # With include_old=true, should return all data
        response = self.client.get("/api/sheds/?include_old=true")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 2)
        
        # With include_old=false, should filter out old data
        response = self.client.get("/api/sheds/?include_old=false")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)


class CalendarEventAPITestCase(TestCase):
    """Test CalendarEvent API endpoints."""

    def setUp(self):
        self.client = APIClient()
        recent_date = date.today() - timedelta(days=30)
        self.truckload = TruckLoad.objects.create(
            year=date.today().year, 
            load_number=1, 
            pickup_date=recent_date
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
        # Use current year to ensure they pass the date filter
        for i in range(60):
            TruckLoad.objects.create(
                year=date.today().year, 
                load_number=i + 1,
                pickup_date=date.today() - timedelta(days=30)  # 1 month ago
            )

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


class ShedCreateAPITestCase(TestCase):
    """Test Shed creation via API endpoints."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username="testuser", password="testpass123"
        )
        self.token = Token.objects.create(user=self.user)
        
        # Create a truckload for testing
        recent_date = date.today() - timedelta(days=30)
        self.truckload = TruckLoad.objects.create(
            year=date.today().year,
            load_number=1,
            pickup_date=recent_date
        )
        
        # Create test shed options
        self.option1 = ShedOption.objects.create(name="Window", code="WIN")
        self.option2 = ShedOption.objects.create(name="Shelf", code="SHF")

    def test_create_shed_without_options_authenticated(self):
        """Test creating a shed without options (authenticated user)."""
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.token.key}")
        
        data = {
            "width": "12",
            "length": "20",
            "style": "M",
            "status": "wl",
            "siding_painted": True,
            "siding_color": "Whi",
            "trim_color": "Brown",
            "roofing_color": "DBla",
            "door_location": "gable",
            "order_date": str(date.today()),
        }
        
        response = self.client.post("/api/sheds/", data, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIn("id", response.data)
        self.assertIn("serial", response.data)
        self.assertEqual(response.data["width"], "12")
        self.assertEqual(response.data["length"], "20")
        self.assertEqual(response.data["status"], "wl")
        
        # Verify shed was created in database
        shed = Shed.objects.get(id=response.data["id"])
        self.assertEqual(shed.width, "12")
        self.assertEqual(shed.length, "20")
        self.assertIsNotNone(shed.serial)  # Auto-generated

    def test_create_shed_with_options(self):
        """Test creating a shed with options."""
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.token.key}")
        
        data = {
            "width": "12",
            "length": "20",
            "style": "M",
            "status": "wl",
            "siding_painted": True,
            "siding_color": "Whi",
            "trim_color": "Brown",
            "roofing_color": "DBla",
            "door_location": "gable",
            "order_date": str(date.today()),
            "options": [
                {
                    "option_id": self.option1.id,
                    "quantity": 2,
                    "note": "Front windows"
                },
                {
                    "option_id": self.option2.id,
                    "quantity": 1,
                    "note": ""
                }
            ]
        }
        
        response = self.client.post("/api/sheds/", data, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIn("id", response.data)
        self.assertIn("options", response.data)
        self.assertEqual(len(response.data["options"]), 2)
        
        # Verify options in response
        self.assertEqual(response.data["options"][0]["option"]["name"], "Window")
        self.assertEqual(response.data["options"][0]["quantity"], 2)
        self.assertEqual(response.data["options"][0]["note"], "Front windows")
        
        # Verify in database
        shed = Shed.objects.get(id=response.data["id"])
        self.assertEqual(shed.option_links.count(), 2)
        
        assignment1 = shed.option_links.get(option=self.option1)
        self.assertEqual(assignment1.quantity, 2)
        self.assertEqual(assignment1.note, "Front windows")

    def test_create_shed_unauthenticated(self):
        """Test that unauthenticated users cannot create sheds."""
        data = {
            "width": "12",
            "length": "20",
            "style": "M",
            "status": "wl",
            "siding_painted": True,
            "siding_color": "Whi",
            "trim_color": "Brown",
            "roofing_color": "DBla",
        }
        
        response = self.client.post("/api/sheds/", data, format="json")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_create_shed_with_load(self):
        """Test creating a shed with a truckload association."""
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.token.key}")
        
        data = {
            "width": "12",
            "length": "20",
            "style": "M",
            "status": "ordd",
            "siding_painted": True,
            "siding_color": "Whi",
            "trim_color": "Brown",
            "roofing_color": "DBla",
            "load_id": self.truckload.id,
            "order_date": str(date.today()),
        }
        
        response = self.client.post("/api/sheds/", data, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIsNotNone(response.data["load"])
        self.assertEqual(response.data["load"]["id"], self.truckload.id)

    def test_create_shed_serial_autogenerated(self):
        """Test that serial number is auto-generated if not provided."""
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.token.key}")
        
        data = {
            "width": "12",
            "length": "20",
            "style": "M",
            "status": "wl",
            "siding_painted": True,
            "siding_color": "Whi",
            "trim_color": "Brown",
            "roofing_color": "DBla",
        }
        
        response = self.client.post("/api/sheds/", data, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIsNotNone(response.data["serial"])
        self.assertTrue(len(response.data["serial"]) > 0)

    def test_create_shed_validation_error(self):
        """Test that validation errors return 400 Bad Request."""
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.token.key}")
        
        # Missing required fields
        data = {
            "width": "12",
            # Missing length, style, status, etc.
        }
        
        response = self.client.post("/api/sheds/", data, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_update_shed_with_options(self):
        """Test updating a shed with options replaces existing options."""
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.token.key}")
        
        # Create a shed with one option
        shed = Shed.objects.create(
            width="12",
            length="20",
            style="M",
            status="wl",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Brown",
            roofing_color="DBla",
        )
        ShedOptionAssignment.objects.create(
            shed=shed,
            option=self.option1,
            quantity=1,
            note="Original"
        )
        
        # Update with different options
        data = {
            "width": "12",
            "length": "20",
            "style": "M",
            "status": "ordd",  # Changed status
            "siding_painted": True,
            "siding_color": "Whi",
            "trim_color": "Brown",
            "roofing_color": "DBla",
            "options": [
                {
                    "option_id": self.option2.id,
                    "quantity": 3,
                    "note": "Updated option"
                }
            ]
        }
        
        response = self.client.put(f"/api/sheds/{shed.id}/", data, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "ordd")
        self.assertEqual(len(response.data["options"]), 1)
        self.assertEqual(response.data["options"][0]["option"]["id"], self.option2.id)
        
        # Verify in database
        shed.refresh_from_db()
        self.assertEqual(shed.option_links.count(), 1)
        self.assertEqual(shed.option_links.first().option, self.option2)

    def test_update_shed_without_options_field(self):
        """Test updating a shed without options field preserves existing options."""
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.token.key}")
        
        # Create a shed with an option
        shed = Shed.objects.create(
            width="12",
            length="20",
            style="M",
            status="wl",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Brown",
            roofing_color="DBla",
        )
        ShedOptionAssignment.objects.create(
            shed=shed,
            option=self.option1,
            quantity=1,
            note="Original"
        )
        
        # Update without options field
        data = {
            "width": "12",
            "length": "20",
            "style": "M",
            "status": "ordd",  # Changed status
            "siding_painted": True,
            "siding_color": "Whi",
            "trim_color": "Brown",
            "roofing_color": "DBla",
        }
        
        response = self.client.put(f"/api/sheds/{shed.id}/", data, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "ordd")
        
        # Options should be preserved
        shed.refresh_from_db()
        self.assertEqual(shed.option_links.count(), 1)

    def test_get_shed_includes_options(self):
        """Test that GET requests include options in the response."""
        # Create a shed with options
        shed = Shed.objects.create(
            width="12",
            length="20",
            style="M",
            status="inv",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Brown",
            roofing_color="DBla",
            order_date=date.today(),
        )
        ShedOptionAssignment.objects.create(
            shed=shed,
            option=self.option1,
            quantity=2,
            note="Test note"
        )
        
        response = self.client.get(f"/api/sheds/{shed.id}/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("options", response.data)
        self.assertEqual(len(response.data["options"]), 1)
        self.assertEqual(response.data["options"][0]["option"]["name"], "Window")
        self.assertEqual(response.data["options"][0]["quantity"], 2)
        self.assertEqual(response.data["options"][0]["note"], "Test note")

    def test_delete_shed_authenticated(self):
        """Test that authenticated users can delete sheds."""
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.token.key}")
        
        shed = Shed.objects.create(
            width="12",
            length="20",
            style="M",
            status="wl",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Brown",
            roofing_color="DBla",
        )
        
        response = self.client.delete(f"/api/sheds/{shed.id}/")
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        
        # Verify shed was deleted
        self.assertFalse(Shed.objects.filter(id=shed.id).exists())

    def test_delete_shed_unauthenticated(self):
        """Test that unauthenticated users cannot delete sheds."""
        shed = Shed.objects.create(
            width="12",
            length="20",
            style="M",
            status="wl",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Brown",
            roofing_color="DBla",
        )
        
        response = self.client.delete(f"/api/sheds/{shed.id}/")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        
        # Verify shed was not deleted
        self.assertTrue(Shed.objects.filter(id=shed.id).exists())



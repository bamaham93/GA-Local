"""
Tests for the GA-Local REST API.

These tests verify API endpoints, authentication, permissions, and data serialization.
"""

from datetime import date, timedelta

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from inventory.models import (
    HistoricalInventoryItem,
    Shed,
    ShedOption,
    ShedOptionAssignment,
    TruckLoad,
)
from leadtime.models import LeadTime, Manufacturer
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient
from schedule.models import CalendarEvent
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


class APIDocumentationTestCase(TestCase):
    """Test OpenAPI schema and interactive documentation endpoints."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="apidocs")
        self.client.force_authenticate(user=self.user)

    def test_openapi_schema_endpoint_available(self):
        response = self.client.get("/api/schema/?format=json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["openapi"], "3.0.3")
        self.assertIn("/api/sheds/", response.data["paths"])
        self.assertIn("/api/historical-inventory/", response.data["paths"])
        self.assertIn("/api/offline/sync/", response.data["paths"])

    def test_schema_documents_include_old_query_parameter(self):
        response = self.client.get("/api/schema/?format=json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        parameters = response.data["paths"]["/api/sheds/"]["get"]["parameters"]
        parameter_names = {parameter["name"] for parameter in parameters}
        self.assertIn("include_old", parameter_names)

    def test_schema_includes_security_definitions(self):
        response = self.client.get("/api/schema/?format=json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        security_schemes = response.data["components"]["securitySchemes"]
        self.assertTrue(security_schemes)
        self.assertIn(
            "security",
            response.data["paths"]["/api/sheds/"]["get"],
        )

    def test_swagger_ui_endpoint_available(self):
        response = self.client.get("/api/docs/swagger/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertContains(response, "swagger-ui")

    def test_redoc_endpoint_available(self):
        response = self.client.get("/api/docs/redoc/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertContains(response, "redoc")


class TruckLoadAPITestCase(TestCase):
    """Test TruckLoad API endpoints."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="apiuser", password="testpass123")
        self.client.force_authenticate(user=self.user)
        # Use a recent date (within last month)
        recent_date = date.today() - timedelta(days=30)
        self.truckload = TruckLoad.objects.create(
            year=date.today().year, load_number=1, pickup_date=recent_date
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
            year=eight_months_ago.year, load_number=99, pickup_date=eight_months_ago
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
            year=date.today().year, load_number=2, pickup_date=two_months_ago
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
            year=eight_months_ago.year, load_number=99, pickup_date=eight_months_ago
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
        self.user = User.objects.create_user(username="apiuser", password="testpass123")
        self.client.force_authenticate(user=self.user)
        # Use a recent date
        recent_date = date.today() - timedelta(days=30)
        self.truckload = TruckLoad.objects.create(
            year=date.today().year, load_number=1, pickup_date=recent_date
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
        self.assertIn("lp_smart_siding", response.data)
        self.assertTrue(response.data["lp_smart_siding"])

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


class HistoricalInventoryItemAPITestCase(TestCase):
    """Test historical-only inventory API endpoints."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="historical-api")
        self.token = Token.objects.create(user=self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.token.key}")

        self.item = HistoricalInventoryItem.objects.create(
            vendor_code="COULAN",
            serial_number="CL18403",
            raw_description=(
                "Country Lane 12' Wood Octagon Gazebo\n"
                "Style: New England\n"
                "Shingle Color: Dual Brown"
            ),
            date_purchased_from_vendor=date(2018, 2, 27),
            customer_code="PTR",
            status="Sold",
            product_category="Gazebo",
            material="Wood",
            width=12,
            parsed_attributes={
                "style": "New England",
                "shingle_color": "Dual Brown",
            },
            duplicate_key="sample-duplicate-key",
            source_row_number=1,
            source_name="sample-export",
        )

    def test_list_historical_inventory_items(self):
        response = self.client.get("/api/historical-inventory/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["serial_number"], "CL18403")

    def test_search_historical_inventory_items_by_serial(self):
        response = self.client.get("/api/historical-inventory/?search=CL18403")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)

    def test_create_historical_inventory_item(self):
        data = {
            "vendor_code": "coulan",
            "serial_number": "cl18404",
            "raw_description": "Country Lane 10' Vinyl Octagon Gazebo",
            "date_purchased_from_vendor": "2018-02-27",
            "customer_code": "barmil",
            "status": "sold",
            "product_category": "gazebo",
            "material": "vinyl",
            "width": 10,
            "length": None,
            "parsed_attributes": {
                "style": "Country",
                "color": "White (standard)",
            },
            "duplicate_key": "another-duplicate-key",
            "source_row_number": 2,
            "source_name": "sample-export",
        }

        response = self.client.post(
            "/api/historical-inventory/",
            data,
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["serial_number"], "CL18404")
        self.assertEqual(response.data["vendor_code"], "COULAN")
        self.assertEqual(response.data["customer_code"], "BARMIL")
        self.assertEqual(response.data["parsed_attributes"]["style"], "Country")

    def test_create_historical_inventory_item_rejects_duplicate_serial(self):
        data = {
            "vendor_code": "COULAN",
            "serial_number": "cl18403",
            "raw_description": "Duplicate record",
        }

        response = self.client.post(
            "/api/historical-inventory/",
            data,
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("serial_number", response.data)

    def test_create_historical_inventory_item_requires_authentication(self):
        self.client.credentials()

        response = self.client.post(
            "/api/historical-inventory/",
            {"serial_number": "CL99999"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


class CalendarEventAPITestCase(TestCase):
    """Test CalendarEvent API endpoints."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="apiuser", password="testpass123")
        self.client.force_authenticate(user=self.user)
        recent_date = date.today() - timedelta(days=30)
        self.truckload = TruckLoad.objects.create(
            year=date.today().year, load_number=1, pickup_date=recent_date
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
        self.user = User.objects.create_user(username="apiuser", password="testpass123")
        self.client.force_authenticate(user=self.user)
        self.manufacturer, _ = Manufacturer.objects.get_or_create(
            code="COULAN",
            defaults={"name": "Coulan", "description": "Coulan"},
        )
        self.leadtime = LeadTime.objects.create(
            manufacturer=self.manufacturer,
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
        self.user = User.objects.create_user(username="apiuser", password="testpass123")
        self.client.force_authenticate(user=self.user)
        self.alias = SerialAlias.objects.create(
            photo_serial="OLD-123", actual_serial="NEW-456"
        )

    def test_list_serialaliases(self):
        """Test listing all serial aliases."""
        response = self.client.get("/api/serialaliases/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)


class ShedOptionAPITestCase(TestCase):
    """Test ShedOption API endpoints."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="apiuser", password="testpass123")
        self.client.force_authenticate(user=self.user)
        self.option = ShedOption.objects.create(
            name="Ridge Vent",
            code="RV-001",
            default_note="Install centered",
            is_locatable=True,
            floorplan_width_ft="2.50",
            floorplan_depth_ft="0.50",
        )

    def test_list_shedoptions(self):
        """Test listing all shed options."""
        response = self.client.get("/api/shedoptions/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        # The migration seeds legitimate catalog rows, so test the complete
        # count rather than assuming this fixture is the only option.
        self.assertEqual(response.data["count"], ShedOption.objects.count())
        response = self.client.get("/api/shedoptions/", {"search": self.option.code})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)
        result = response.data["results"][0]
        self.assertEqual(result["id"], self.option.pk)
        self.assertEqual(result["name"], "Ridge Vent")
        self.assertEqual(result["code"], "RV-001")
        self.assertEqual(result["default_note"], "Install centered")
        self.assertTrue(result["is_locatable"])
        self.assertEqual(result["floorplan_width_ft"], "2.50")
        self.assertEqual(result["floorplan_depth_ft"], "0.50")

    def test_list_shedoptions_requires_authentication(self):
        """Test that shed options endpoint requires authentication."""
        unauthenticated_client = APIClient()
        response = unauthenticated_client.get("/api/shedoptions/")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


class ShedFieldChoicesAPITestCase(TestCase):
    """Test Shed field choices metadata endpoint."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="apiuser", password="testpass123")
        self.client.force_authenticate(user=self.user)

    def test_get_shed_field_choices(self):
        """Test retrieval of allowed choices for shed fields."""
        response = self.client.get("/api/shed-field-choices/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("fields", response.data)

        fields_by_name = {field["name"]: field for field in response.data["fields"]}
        self.assertIn("width", fields_by_name)
        self.assertIn("status", fields_by_name)
        self.assertIn("door_location", fields_by_name)

        width_choices = fields_by_name["width"]["choices"]
        status_choices = fields_by_name["status"]["choices"]
        self.assertIn({"value": "12", "label": "12"}, width_choices)
        self.assertIn({"value": "inv", "label": "Inventory"}, status_choices)
        self.assertFalse(fields_by_name["width"]["allow_blank"])
        self.assertFalse(fields_by_name["width"]["allow_null"])
        self.assertTrue(fields_by_name["door_location"]["allow_blank"])
        self.assertTrue(fields_by_name["door_location"]["allow_null"])

    def test_get_shed_field_choices_requires_authentication(self):
        """Test that shed field choices endpoint requires authentication."""
        unauthenticated_client = APIClient()
        response = unauthenticated_client.get("/api/shed-field-choices/")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


class APIPaginationTestCase(TestCase):
    """Test API pagination."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="apiuser", password="testpass123")
        self.client.force_authenticate(user=self.user)
        # Create 60 truckloads to test pagination (default page size is 50)
        # Use current year to ensure they pass the date filter
        for i in range(60):
            TruckLoad.objects.create(
                year=date.today().year,
                load_number=i + 1,
                pickup_date=date.today() - timedelta(days=30),  # 1 month ago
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
        self.client.force_authenticate(user=self.user)

        # Create a truckload for testing
        recent_date = date.today() - timedelta(days=30)
        self.truckload = TruckLoad.objects.create(
            year=date.today().year, load_number=1, pickup_date=recent_date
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
                {"option_id": self.option1.id, "quantity": 2, "note": "Front windows"},
                {"option_id": self.option2.id, "quantity": 1, "note": ""},
            ],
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
        self.client.force_authenticate(user=None)
        self.client.credentials()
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
            shed=shed, option=self.option1, quantity=1, note="Original"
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
                {"option_id": self.option2.id, "quantity": 3, "note": "Updated option"}
            ],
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
            shed=shed, option=self.option1, quantity=1, note="Original"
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
            shed=shed, option=self.option1, quantity=2, note="Test note"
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
        self.client.force_authenticate(user=None)
        self.client.credentials()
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


# ---------------------------------------------------------------------------
# PWA views
# ---------------------------------------------------------------------------


class ManifestViewTestCase(TestCase):
    """Tests for the /manifest.webmanifest endpoint."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="pwauser", password="testpass123")
        self.client.force_login(self.user)

    def test_manifest_returns_200(self):
        """GET /manifest.webmanifest should return HTTP 200."""
        response = self.client.get("/manifest.webmanifest")
        self.assertEqual(response.status_code, 200)

    def test_manifest_content_type(self):
        """Response should use the application/manifest+json content type."""
        response = self.client.get("/manifest.webmanifest")
        self.assertIn("application/manifest+json", response["Content-Type"])

    def test_manifest_required_keys(self):
        """Manifest JSON must include the required PWA fields."""
        response = self.client.get("/manifest.webmanifest")
        data = response.json()
        for key in ("name", "short_name", "start_url", "display", "icons", "scope"):
            self.assertIn(key, data, f"Missing manifest key: {key}")

    def test_manifest_icons_have_purpose(self):
        """All icon entries should declare a 'purpose' that includes 'maskable'."""
        response = self.client.get("/manifest.webmanifest")
        icons = response.json()["icons"]
        self.assertTrue(len(icons) >= 2)
        for icon in icons:
            self.assertIn("maskable", icon["purpose"])

    def test_manifest_scope_is_root(self):
        """Manifest scope should be '/' so the full app is in scope."""
        response = self.client.get("/manifest.webmanifest")
        self.assertEqual(response.json()["scope"], "/")


class ServiceWorkerViewTestCase(TestCase):
    """Tests for the /sw.js endpoint."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="pwauser", password="testpass123")
        self.client.force_login(self.user)

    def test_sw_returns_200(self):
        """GET /sw.js should return HTTP 200."""
        response = self.client.get("/sw.js")
        self.assertEqual(response.status_code, 200)

    def test_sw_content_type(self):
        """Response should use application/javascript content type."""
        response = self.client.get("/sw.js")
        self.assertIn("application/javascript", response["Content-Type"])

    def test_sw_allowed_header(self):
        """Response must include Service-Worker-Allowed: / so the SW can
        control the full site even though the script is served from /sw.js."""
        response = self.client.get("/sw.js")
        self.assertEqual(response["Service-Worker-Allowed"], "/")

    def test_sw_no_store_cache_control(self):
        """Service worker scripts must not be cached by the browser."""
        response = self.client.get("/sw.js")
        self.assertEqual(response["Cache-Control"], "no-store")

    def test_sw_contains_offline_url(self):
        """SW source must reference /offline/ as the fallback page."""
        response = self.client.get("/sw.js")
        self.assertIn(b"/offline/", response.content)

    def test_sw_bypasses_smtp_diagnostic_pages(self):
        """SMTP diagnostic pages should not be served from stale PWA cache."""
        response = self.client.get("/sw.js")
        self.assertIn(b"/webtools/email-test/", response.content)
        self.assertIn(b"/webtools/email-credentials/", response.content)
        self.assertIn(b"NETWORK_ONLY_PATH_PREFIXES", response.content)

    @override_settings(BUILD_NUMBER="264001", DEBUG=False)
    def test_sw_versions_app_stylesheet_cache_url(self):
        """SW should cache the same versioned app stylesheet URL used by pages."""
        response = self.client.get("/sw.js")

        self.assertIn(b"const VERSION = '264001';", response.content)
        self.assertIn(b"/static/css/stylesheet.css?v=264001", response.content)


class CrossCutHealthViewTestCase(TestCase):
    """Tests for the public /api/health/ discovery endpoint."""

    def test_health_returns_200_without_authentication(self):
        response = self.client.get("/api/health/")
        self.assertEqual(response.status_code, 200)

    @override_settings(
        BUILD_NUMBER="264001",
        CROSSCUT_DISCOVERY_ENV="production",
        CROSSCUT_DISCOVERY_SERVICE_NAME="CrossCut",
        CROSSCUT_DISCOVERY_SERVICE_TYPE="_crosscut._tcp.local.",
        CROSSCUT_DISCOVERY_HEALTH_PATH="/api/health/",
    )
    def test_health_returns_discovery_metadata(self):
        response = self.client.get("/api/health/")
        self.assertEqual(response.json()["status"], "ok")
        self.assertEqual(response.json()["app"], "CrossCut")
        self.assertEqual(response.json()["env"], "production")
        self.assertEqual(response.json()["version"], "264001")
        self.assertEqual(response.json()["service"]["name"], "CrossCut")
        self.assertEqual(response.json()["service"]["type"], "_crosscut._tcp.local.")
        self.assertEqual(response.json()["service"]["health_path"], "/api/health/")

    @override_settings(CROSSCUT_DISCOVERY_SERVICE_TYPE="_crosscut._tcp.local")
    def test_health_normalizes_service_type(self):
        response = self.client.get("/api/health/")
        self.assertEqual(response.json()["service"]["type"], "_crosscut._tcp.local.")

    def test_health_rejects_post(self):
        response = self.client.post("/api/health/")
        self.assertEqual(response.status_code, 405)


class OpenAPIDocsTestCase(TestCase):
    """Tests for OpenAPI schema and UI documentation endpoints."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="docsuser")
        self.client.force_authenticate(user=self.user)

    def test_schema_endpoint_available_with_auth(self):
        response = self.client.get("/api/schema/?format=json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("openapi", response.json())
        self.assertIn("/api/sheds/", response.json().get("paths", {}))
        self.assertIn("/api/historical-inventory/", response.json().get("paths", {}))

    def test_swagger_ui_endpoint_available_with_auth(self):
        response = self.client.get("/api/docs/swagger/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertContains(response, "swagger-ui", status_code=200)

    def test_redoc_ui_endpoint_available_with_auth(self):
        response = self.client.get("/api/docs/redoc/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertContains(response, "redoc", status_code=200)

    def test_schema_endpoint_requires_authentication(self):
        self.client.force_authenticate(user=None)
        response = self.client.get("/api/schema/?format=json")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


class LANHostnameConfigTestCase(TestCase):
    """Tests that settings permit access via crosscut / crosscut.local hostnames."""

    def test_crosscut_local_in_allowed_hosts(self):
        from django.conf import settings

        self.assertIn("crosscut.local", settings.ALLOWED_HOSTS)

    def test_crosscut_bare_in_allowed_hosts(self):
        from django.conf import settings

        self.assertIn("crosscut", settings.ALLOWED_HOSTS)

    def test_greenacres_local_in_allowed_hosts(self):
        from django.conf import settings

        self.assertIn("greenacres.local", settings.ALLOWED_HOSTS)

    def test_raspberrypi_local_in_allowed_hosts(self):
        from django.conf import settings

        self.assertIn("raspberrypi.local", settings.ALLOWED_HOSTS)

    def test_csrf_trusted_origins_includes_crosscut_local(self):
        from django.conf import settings

        trusted = getattr(settings, "CSRF_TRUSTED_ORIGINS", [])
        self.assertIn("http://crosscut.local:8000", trusted)

    def test_csrf_trusted_origins_includes_crosscut_bare(self):
        from django.conf import settings

        trusted = getattr(settings, "CSRF_TRUSTED_ORIGINS", [])
        self.assertIn("http://crosscut:8000", trusted)

    def test_csrf_trusted_origins_include_nginx_hostnames(self):
        from django.conf import settings

        trusted = getattr(settings, "CSRF_TRUSTED_ORIGINS", [])
        self.assertIn("http://greenacres.local", trusted)
        self.assertIn("http://raspberrypi.local", trusted)

    @override_settings(ALLOWED_HOSTS=["crosscut", "crosscut.local"])
    def test_health_endpoint_responds_via_crosscut_local_host_header(self):
        """Health endpoint should be reachable when Host header is crosscut.local."""
        response = self.client.get("/api/health/", HTTP_HOST="crosscut.local")
        self.assertEqual(response.status_code, 200)

    @override_settings(ALLOWED_HOSTS=["crosscut", "crosscut.local"])
    def test_health_endpoint_responds_via_crosscut_bare_host_header(self):
        """Health endpoint should be reachable when Host header is crosscut."""
        response = self.client.get("/api/health/", HTTP_HOST="crosscut")
        self.assertEqual(response.status_code, 200)


class OfflinePageTestCase(TestCase):
    """Tests for the /offline/ fallback page."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="pwauser", password="testpass123")
        self.client.force_login(self.user)

    def test_offline_page_returns_200(self):
        """GET /offline/ should return HTTP 200."""
        response = self.client.get("/offline/")
        self.assertEqual(response.status_code, 200)

    def test_offline_page_contains_retry_button(self):
        """Offline page should contain a way for users to retry."""
        response = self.client.get("/offline/")
        # The page has either a reload button or a link back to /
        self.assertTrue(
            b"reload" in response.content.lower() or b'href="/"' in response.content
        )


class OfflineSyncViewTestCase(TestCase):
    """Tests for the GET /api/offline/sync/ aggregated snapshot endpoint."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username="syncuser", password="syncpass123"
        )
        self.token = Token.objects.create(user=self.user)

    def test_sync_requires_authentication(self):
        """Unauthenticated requests should be rejected with 401."""
        response = self.client.get("/api/offline/sync/")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_sync_returns_200_authenticated(self):
        """Authenticated requests should return HTTP 200."""
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.token.key}")
        response = self.client.get("/api/offline/sync/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_sync_response_keys(self):
        """Response must contain the expected top-level keys."""
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.token.key}")
        response = self.client.get("/api/offline/sync/")
        for key in (
            "generated_at",
            "sheds",
            "truckloads",
            "leadtimes",
            "events",
            "serial_aliases",
        ):
            self.assertIn(key, response.data, f"Missing key in sync response: {key}")

    def test_sync_generated_at_is_iso_timestamp_string(self):
        """generated_at should be serialized as an ISO timestamp string."""
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.token.key}")
        response = self.client.get("/api/offline/sync/")
        self.assertIsInstance(response.data["generated_at"], str)

    def test_sync_response_is_not_paginated(self):
        """The sync response must not be wrapped in a paginated envelope."""
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.token.key}")
        response = self.client.get("/api/offline/sync/")
        # Paginated responses have 'count', 'next', 'results'; we must not.
        self.assertNotIn("count", response.data)
        self.assertNotIn("results", response.data)

    def test_sync_includes_shed_data(self):
        """If sheds exist they should appear in the snapshot."""
        Shed.objects.create(
            width="10",
            length="12",
            style="M",
            status="inv",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Brown",
            roofing_color="DBla",
            order_date=date.today(),
        )
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.token.key}")
        response = self.client.get("/api/offline/sync/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(response.data["sheds"]), 1)

    def test_sync_includes_truckload_data(self):
        """If truckloads exist they should appear in the snapshot."""
        TruckLoad.objects.create(
            year=date.today().year,
            load_number=77,
            pickup_date=date.today() - timedelta(days=10),
        )
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.token.key}")
        response = self.client.get("/api/offline/sync/")
        self.assertGreaterEqual(len(response.data["truckloads"]), 1)

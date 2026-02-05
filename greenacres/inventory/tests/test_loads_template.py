from datetime import date
from urllib.parse import unquote_plus

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from inventory.models import Shed, TruckLoad

User = get_user_model()


class LoadScheduleTemplateTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="viewer", password="pw")
        self.client.force_login(self.user)

    def test_load_cards_show_calendar_strings_with_copy_inputs(self):
        load = TruckLoad.objects.create(
            year=2025, load_number=12, pickup_date=date(2025, 9, 1)
        )
        shed = Shed.objects.create(
            serial="LS25001",
            width="10",
            length="12",
            style="M",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status="ordd",
            customer_code="ABC123",
            pickup_date=date(2025, 9, 1),
            load=load,
        )

        response = self.client.get(reverse("loads"))

        elk_code = (
            f"{shed.serial}~{shed.width}x{shed.length}"
            f"{'NED' if shed.NED else ''}"
            f"{'P' if shed.siding_painted else 'V'}"
            f"{shed.display_abbreviation()}"
            f"{'~KIT' if shed.is_kit else ''}"
            f"~{shed.customer_code}~f/d {shed.pickup_date:%m/%d/%Y}~JMM"
        )
        marietta_code = (
            f"Shed~{shed.customer_code}~{shed.width}x{shed.length}"
            f"{'NED' if shed.NED else ''}"
            f"{'P' if shed.siding_painted else 'V'}"
            f"{shed.display_abbreviation()}"
            f"{'~KIT' if shed.is_kit else ''}"
            f"~JMM"
        )
        load_summary = f"Load: #2025-12 10 wide 12 ft"

        self.assertContains(response, 'class="card-header', html=False)
        self.assertContains(response, shed.serial)
        self.assertContains(response, "Elk Calendar")
        self.assertContains(response, "Marietta Calendar")
        self.assertContains(response, elk_code)
        self.assertContains(response, marietta_code)
        self.assertContains(response, load_summary)
        self.assertContains(response, "Elk Calendar Load Header")

    def test_calendar_buttons_use_correct_titles(self):
        """Test that Elk and Marietta calendar buttons use the correct event titles."""
        load = TruckLoad.objects.create(
            year=2025, load_number=12, pickup_date=date(2025, 9, 1)
        )
        shed = Shed.objects.create(
            serial="LS25001",
            width="10",
            length="12",
            style="M",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status="ordd",
            customer_code="ABC123",
            pickup_date=date(2025, 9, 1),
            load=load,
        )

        response = self.client.get(reverse("loads"))

        # Expected titles for calendar events
        elk_title = (
            f"{shed.serial}~{shed.width}x{shed.length}"
            f"{'NED' if shed.NED else ''}"
            f"{'P' if shed.siding_painted else 'V'}"
            f"{shed.display_abbreviation()}"
            f"{'~KIT' if shed.is_kit else ''}"
            f"~{shed.customer_code}~f/d {shed.pickup_date:%m/%d/%Y}~JMM"
        )
        marietta_title = (
            f"Shed~{shed.customer_code}~{shed.width}x{shed.length}"
            f"{'NED' if shed.NED else ''}"
            f"{'P' if shed.siding_painted else 'V'}"
            f"{shed.display_abbreviation()}"
            f"{'~KIT' if shed.is_kit else ''}"
            f"~JMM"
        )

        # Decode the response content to check URLs contain the correct titles
        content = response.content.decode("utf-8")
        
        # Check that the Elk calendar URL contains the Elk title
        # Google Calendar uses "text=" parameter for the title
        # The URLs are HTML-encoded in the response, so we check for the URL-encoded title
        from urllib.parse import quote_plus
        elk_title_encoded = quote_plus(elk_title)
        self.assertIn(f"text={elk_title_encoded}", content)
        
        # Check that the Marietta calendar URL contains the Marietta title
        marietta_title_encoded = quote_plus(marietta_title)
        self.assertIn(f"text={marietta_title_encoded}", content)

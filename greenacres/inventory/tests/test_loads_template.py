from datetime import date
from urllib.parse import quote_plus

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from inventory.models import ExtraLoadItem, Shed, ShedShipmentPart, TruckLoad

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
        self.assertContains(response, f'href="{reverse("edit_shed", args=[shed.id])}"')
        self.assertContains(response, f"👤 Customer: {shed.customer_code}")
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
        elk_title_encoded = quote_plus(elk_title)
        self.assertIn(f"text={elk_title_encoded}", content)
        
        # Check that the Marietta calendar URL contains the Marietta title
        marietta_title_encoded = quote_plus(marietta_title)
        self.assertIn(f"text={marietta_title_encoded}", content)


    def test_calendar_details_include_containment_and_load_notes(self):
        container_load = TruckLoad.objects.create(
            year=2025, load_number=99, pickup_date=date(2025, 10, 1), notes="Deliver before noon"
        )
        container = Shed.objects.create(
            serial="LSC0001",
            width="10",
            length="16",
            style="M",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status="ordd",
            customer_code="CON123",
            load=container_load,
        )
        kit = Shed.objects.create(
            serial="LSK0001",
            width="8",
            length="12",
            style="M",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status="ordd",
            customer_code="KIT123",
            notes="Wrap tightly",
            contained_in_shed=container,
            pickup_date=date(2025, 10, 1),
            load=container_load,
            is_kit=True,
        )

        response = self.client.get(reverse("loads"))
        content = response.content.decode("utf-8")

        details = quote_plus(
            f"Contained inside of {container.serial}\n"
            f"Customer: {kit.customer_code}\n"
            f"Load Notes: {container_load.notes}\n"
            f"Shed Notes: {kit.notes}"
        )
        self.assertIn(f"details={details}", content)

    def test_other_load_item_calendar_buttons_use_correct_titles(self):
        load = TruckLoad.objects.create(
            year=2025, load_number=21, pickup_date=date(2025, 9, 11)
        )
        item = ExtraLoadItem.objects.create(
            name="Generator",
            serial="GEN-21",
            width="6",
            length="8",
            load=load,
        )

        response = self.client.get(reverse("loads"))
        content = response.content.decode("utf-8")

        elk_title = f"{item.serial}~{item.width}x{item.length}~OTHER~{item.name}"
        marietta_title = (
            f"Other~{item.serial}~{item.width}x{item.length}~{item.name}~JMM"
        )

        self.assertIn(f"text={quote_plus(elk_title)}", content)
        self.assertIn(f"text={quote_plus(marietta_title)}", content)


    def test_load_cards_and_copy_modal_include_other_load_items(self):
        load = TruckLoad.objects.create(
            year=2025, load_number=14, pickup_date=date(2025, 9, 3)
        )
        container = Shed.objects.create(
            serial="LS25010",
            width="10",
            length="12",
            style="M",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status="ordd",
            customer_code="ABC123",
            pickup_date=date(2025, 9, 3),
            load=load,
        )
        item = ExtraLoadItem.objects.create(
            name="Patio Furniture",
            serial="FURN900",
            width="6",
            length="10",
            load=load,
            notes="Keep wrapped",
        )
        item.contained_in_sheds.add(container)
        part = ShedShipmentPart.objects.create(
            shed=container,
            part_name="Wall Section",
            width="8",
            length="12",
            load=load,
        )

        response = self.client.get(reverse("loads"))

        self.assertContains(response, "Other Load")
        self.assertContains(response, "Shed Part")
        self.assertContains(response, "Patio Furniture")
        self.assertContains(response, "Contained in:")
        self.assertContains(response, "Keep wrapped")
        self.assertContains(response, "on deck")
        self.assertContains(response, "FURN900~6x10~OTHER~Patio Furniture")
        self.assertContains(response, "Other~FURN900~6x10~Patio Furniture~JMM")
        self.assertContains(response, "data-copy-target=\"elk-14-extra-item-1\"")
        self.assertContains(response, "data-copy-target=\"marietta-14-extra-item-1\"")
        self.assertContains(response, "Part~LS25010-Wall Section~8x12~LS25010~JMM")

    def test_on_deck_extra_item_length_counts_when_width_missing(self):
        load = TruckLoad.objects.create(
            year=2025, load_number=20, pickup_date=date(2025, 9, 10)
        )
        ExtraLoadItem.objects.create(
            name="Long Pipe",
            serial="PIPE-1",
            width="",
            length="16",
            load=load,
        )

        response = self.client.get(reverse("loads"))

        self.assertContains(response, "Load: #2025-20 16 ft")


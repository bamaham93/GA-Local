from datetime import date
from urllib.parse import quote_plus

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from inventory.calendar_utils import following_monday
from inventory.models import (
    ChecklistTemplate,
    ChecklistTemplateItem,
    ExtraLoadItem,
    Shed,
    ShedShipmentPart,
    TruckLoad,
)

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

    def test_load_cards_show_contained_kit_without_adding_length(self):
        load = TruckLoad.objects.create(
            year=2025, load_number=15, pickup_date=date(2025, 9, 4)
        )
        template = ChecklistTemplate.objects.create(
            name="Ordered Monterey",
            target_type=ChecklistTemplate.TargetType.SHED,
            category_key="M",
            checklist_type="ordered_shed",
        )
        ChecklistTemplateItem.objects.create(
            template=template,
            label="Confirm kit bundle",
            sort_order=1,
        )
        container = Shed.objects.create(
            serial="LS25015",
            width="10",
            length="16",
            style="M",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status="ordd",
            customer_code="ABC123",
            pickup_date=date(2025, 9, 4),
            load=load,
        )
        contained_kit = Shed.objects.create(
            serial="LS25015K",
            width="8",
            length="12",
            style="M",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status="ordd",
            customer_code="KIT123",
            kit_width="8",
            kit_length="12",
            contained_in_shed=container,
        )

        response = self.client.get(reverse("loads"))
        load_ctx = list(response.context["truck_loads"])[0]

        self.assertContains(response, contained_kit.serial)
        self.assertContains(response, "Contained Kit")
        self.assertContains(response, f"Contained in {container.serial}")
        self.assertContains(
            response,
            reverse("checklist_panel_fragment", args=["shed", contained_kit.id]),
        )
        self.assertEqual(load_ctx.summary_item_count, 2)
        self.assertEqual(load_ctx.summary_total_feet, 16)
        self.assertEqual(load_ctx.summary_incomplete_checklist_tasks, 2)

    def test_load_cards_have_modal_trigger_and_summary(self):
        load = TruckLoad.objects.create(
            year=2025, load_number=13, pickup_date=date(2025, 9, 2)
        )
        Shed.objects.create(
            serial="LS25002",
            width="10",
            length="14",
            style="M",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status="ordd",
            customer_code="ABC124",
            pickup_date=date(2025, 9, 2),
            load=load,
        )

        response = self.client.get(reverse("loads"))

        self.assertContains(response, "View Details")
        self.assertContains(
            response,
            f'data-bs-target="#load-detail-modal-{load.id}"',
            html=False,
        )
        self.assertContains(
            response,
            f'id="load-detail-modal-{load.id}"',
            html=False,
        )
        self.assertContains(response, "1 items")
        self.assertContains(response, "10 wide · 14 ft")

    def test_load_cards_show_ordered_status_badges(self):
        TruckLoad.objects.create(
            year=2025,
            load_number=14,
            pickup_date=date(2025, 9, 3),
            ordered=True,
        )
        TruckLoad.objects.create(
            year=2025, load_number=15, pickup_date=date(2025, 9, 4)
        )

        response = self.client.get(reverse("loads"))

        self.assertContains(response, "✓ Ordered")
        self.assertContains(response, "Not ordered")

    def test_load_summary_shows_incomplete_checklist_tasks(self):
        load = TruckLoad.objects.create(
            year=2025, load_number=18, pickup_date=date(2025, 9, 8)
        )
        Shed.objects.create(
            serial="LS25018",
            width="10",
            length="12",
            style="M",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status="ordd",
            customer_code="CHK001",
            pickup_date=date(2025, 9, 8),
            load=load,
        )

        template = ChecklistTemplate.objects.create(
            name="Mini Shed Checklist",
            target_type=ChecklistTemplate.TargetType.SHED,
            category_key="M",
        )
        ChecklistTemplateItem.objects.create(
            template=template, label="Inspect walls", sort_order=1
        )
        ChecklistTemplateItem.objects.create(
            template=template, label="Verify trim", sort_order=2
        )

        response = self.client.get(reverse("loads"))

        self.assertContains(response, "2 incomplete checklist tasks")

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
            year=2025,
            load_number=99,
            pickup_date=date(2025, 10, 1),
            notes="Deliver before noon",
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
        self.assertContains(response, f'data-copy-target="elk-{load.id}-extra-item-1"')
        self.assertContains(
            response, f'data-copy-target="marietta-{load.id}-extra-item-1"'
        )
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


class CalendarDateOffsetTests(TestCase):
    """Tests that Google Calendar event dates use the Monday following pickup week."""

    def setUp(self):
        self.user = User.objects.create_user(username="caltest", password="pw")
        self.client.force_login(self.user)

    def _calendar_date_str(self, d):
        """Format date as YYYYMMDD for Google Calendar URL assertion."""
        return d.strftime("%Y%m%d")

    def test_single_load_uses_following_monday(self):
        """A single load's calendar event falls on the Monday after its pickup week."""
        # 2025-09-03 is a Wednesday; following Monday = 2025-09-08
        pickup = date(2025, 9, 3)
        expected_cal_date = following_monday(pickup)
        self.assertEqual(expected_cal_date, date(2025, 9, 8))

        load = TruckLoad.objects.create(year=2025, load_number=30, pickup_date=pickup)
        Shed.objects.create(
            serial="CAL001",
            width="10",
            length="12",
            style="M",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status="ordd",
            customer_code="TST001",
            load=load,
        )

        response = self.client.get(reverse("loads"))
        content = response.content.decode("utf-8")

        # Calendar URL must include the following Monday, not the pickup date
        self.assertIn(self._calendar_date_str(expected_cal_date), content)
        self.assertNotIn(
            f"dates={self._calendar_date_str(pickup)}",
            content,
            "Calendar URL should not use the raw pickup date",
        )

    def test_two_loads_same_week_get_monday_and_tuesday(self):
        """Two loads in the same pickup week get Monday (+0) and Tuesday (+1)."""
        # Both pickups are in the same ISO week (Sep 1–7, 2025)
        # Following Monday = Sep 8
        pickup_a = date(2025, 9, 1)  # Monday (load_number=1)
        pickup_b = date(2025, 9, 3)  # Wednesday (load_number=2)
        expected_monday = following_monday(pickup_a)
        self.assertEqual(expected_monday, date(2025, 9, 8))

        load1 = TruckLoad.objects.create(year=2025, load_number=1, pickup_date=pickup_a)
        load2 = TruckLoad.objects.create(year=2025, load_number=2, pickup_date=pickup_b)
        for load, serial in ((load1, "WK2501"), (load2, "WK2502")):
            Shed.objects.create(
                serial=serial,
                width="10",
                length="12",
                style="M",
                siding_painted=True,
                siding_color="Whi",
                trim_color="Black",
                roofing_color="DBla",
                status="ordd",
                customer_code="TST",
                load=load,
            )

        response = self.client.get(reverse("loads"))
        content = response.content.decode("utf-8")

        monday_str = self._calendar_date_str(expected_monday)  # 20250908
        tuesday_str = self._calendar_date_str(
            expected_monday + date.resolution
        )  # 20250909

        self.assertIn(monday_str, content, "First load should use Monday")
        self.assertIn(tuesday_str, content, "Second load should use Tuesday")

    def test_three_loads_same_week_get_mon_tue_wed(self):
        """Three loads in the same pickup week are spread Mon/Tue/Wed."""
        pickup = date(2025, 9, 2)  # Tuesday
        expected_monday = following_monday(pickup)  # 2025-09-08

        for i in (1, 2, 3):
            load = TruckLoad.objects.create(
                year=2025, load_number=i, pickup_date=pickup
            )
            Shed.objects.create(
                serial=f"TRI00{i}",
                width="10",
                length="12",
                style="M",
                siding_painted=True,
                siding_color="Whi",
                trim_color="Black",
                roofing_color="DBla",
                status="ordd",
                customer_code=f"C{i}",
                load=load,
            )

        response = self.client.get(reverse("loads"))
        content = response.content.decode("utf-8")

        from datetime import timedelta

        for offset, label in ((0, "Monday"), (1, "Tuesday"), (2, "Wednesday")):
            d = expected_monday + timedelta(days=offset)
            self.assertIn(
                self._calendar_date_str(d),
                content,
                f"Load {offset + 1} should use {label}",
            )

    def test_loads_in_different_weeks_are_independent(self):
        """Loads in different weeks each start on their own following Monday."""
        # Week 1: pickup Sep 1 → following Mon Sep 8
        # Week 2: pickup Sep 8 → following Mon Sep 15
        load1 = TruckLoad.objects.create(
            year=2025, load_number=10, pickup_date=date(2025, 9, 1)
        )
        load2 = TruckLoad.objects.create(
            year=2025, load_number=11, pickup_date=date(2025, 9, 8)
        )
        for load, serial in ((load1, "DW2510"), (load2, "DW2511")):
            Shed.objects.create(
                serial=serial,
                width="10",
                length="12",
                style="M",
                siding_painted=True,
                siding_color="Whi",
                trim_color="Black",
                roofing_color="DBla",
                status="ordd",
                customer_code="DWT",
                load=load,
            )

        response = self.client.get(reverse("loads"))
        content = response.content.decode("utf-8")

        self.assertIn("20250908", content, "Load 1 calendar should be Sep 8")
        self.assertIn("20250915", content, "Load 2 calendar should be Sep 15")

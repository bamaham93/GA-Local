# file: inventory/tests/test_views.py
import json
from datetime import date
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from accounts.models import UserEmailCredential
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.contrib.messages import get_messages
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from inventory.forms import ShedOptionFormSet
from inventory.models import (
    ChecklistItemState,
    ChecklistTemplate,
    ChecklistTemplateAssignment,
    ChecklistTemplateItem,
    ChecklistVariant,
    NotificationDelivery,
    POShippingShedLink,
    Shed,
    ShedOption,
    ShedOptionAssignment,
    TruckLoad,
)
from notifications.models import RecipientList, RecipientListMember

User = get_user_model()


class ShedReviewViewTests(TestCase):
    def setUp(self):
        self.reviewer1 = User.objects.create_user(
            username="reviewer1",
            password="pass1",
            first_name="Alice",
            last_name="Smith",
        )
        self.reviewer2 = User.objects.create_user(
            username="reviewer2", password="pass2", first_name="Bob", last_name="Jones"
        )
        self.shed = Shed.objects.create(
            serial="LS000001",
            width="10",
            length="16",
            style="M",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status="inv",
        )

    def test_first_review_marks_correct_user(self):
        self.client.login(username="reviewer1", password="pass1")
        self.client.post(reverse("mark_shed_reviewed", args=[self.shed.pk]))
        self.shed.refresh_from_db()
        self.assertEqual(self.shed.reviewed_by_1, self.reviewer1)
        self.assertIsNotNone(self.shed.reviewed_at_1)

    def test_edit_shed_review_is_collapsed_and_sales_checklist_is_removed(self):
        self.client.force_login(self.reviewer1)
        response = self.client.get(reverse("edit_shed", args=[self.shed.pk]))

        self.assertContains(response, '<details class="card mb-4">')
        self.assertContains(response, f"Buildsheet Review – Shed #{self.shed.serial}")
        self.assertContains(response, "Main Structure")
        self.assertContains(response, "Mark as Reviewed")
        self.assertNotContains(response, "Shed Sales Checklist")

    def test_second_review_works_only_for_other_user(self):
        self.shed.reviewed_by_1 = self.reviewer1
        self.shed.save()
        self.client.login(username="reviewer2", password="pass2")
        self.client.post(reverse("mark_shed_reviewed", args=[self.shed.pk]))
        self.shed.refresh_from_db()
        self.assertEqual(self.shed.reviewed_by_2, self.reviewer2)
        self.assertIsNotNone(self.shed.reviewed_at_2)

    def test_same_user_cannot_review_twice(self):
        self.shed.reviewed_by_1 = self.reviewer1
        self.shed.save()
        self.client.login(username="reviewer1", password="pass1")
        self.client.post(reverse("mark_shed_reviewed", args=[self.shed.pk]))
        self.shed.refresh_from_db()
        self.assertIsNone(self.shed.reviewed_by_2)


class InventoryAuthAndParamsTests(TestCase):
    def test_loads_requires_login(self):
        resp = self.client.get(reverse("loads"))
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/accounts/login", resp["Location"])

    def test_unknown_scope_falls_back_to_scheduled(self):
        self.client.force_login(User.objects.create_user(username="u", password="p"))
        # ensure there's at least one scheduled load in the list
        TruckLoad.objects.create(year=2025, load_number=1, pickup_date=date(2025, 1, 1))
        resp = self.client.get(reverse("loads"), {"scope": "wat"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context["scope"], "scheduled")


class InventoryHomeWebsiteLinkTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_user(username="inventory-user"))

    def _create_shed(self, serial, website_url=None):
        return Shed.objects.create(
            serial=serial,
            width="10",
            length="16",
            style="M",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status=Shed.Status.INVENTORY,
            website_url=website_url,
        )

    def test_inventory_home_links_to_all_inventory_shed_tags(self):
        response = self.client.get(reverse("home"))

        self.assertContains(response, "Print All New Shed Tags")
        self.assertContains(
            response,
            f'{reverse("shed_signs_pdf")}?scope=inventory',
        )

    def _create_stock_checklist_template(self):
        template = ChecklistTemplate.objects.create(
            name="Stock Shed",
            target_type=ChecklistTemplate.TargetType.SHED,
            category_key=Shed.Style.MONTEREY,
            checklist_type=ChecklistVariant.STOCK_SHED,
        )
        take = ChecklistTemplateItem.objects.create(
            template=template, label="Photos - Take", sort_order=1
        )
        upload = ChecklistTemplateItem.objects.create(
            template=template, label="Photos - Upload", sort_order=2
        )
        ChecklistTemplateItem.objects.create(
            template=template, label="Price Tag", sort_order=3
        )
        return template, take, upload

    def test_website_button_links_when_url_exists_and_disables_without_url(self):
        self._create_shed(
            "LS000101",
            website_url="https://www.greenacresoutdoor.com/sheds/ls000101/",
        )
        self._create_shed("LS000102")

        response = self.client.get(reverse("home"))

        self.assertContains(
            response,
            'href="https://www.greenacresoutdoor.com/sheds/ls000101/"',
        )
        self.assertContains(response, 'target="_blank"')
        self.assertContains(response, 'rel="noopener noreferrer"')
        self.assertContains(response, "Website")
        self.assertContains(response, 'class="btn btn-soft-info btn-sm disabled"')
        self.assertContains(response, 'aria-disabled="true"')
        self.assertContains(response, 'tabindex="-1"')

    def test_home_shows_photo_checklist_statuses_for_inventory_sheds(self):
        shed = self._create_shed("LS000103")
        shed.customer_code = "GAGA"
        shed.save(update_fields=["customer_code"])
        _template, take, _upload = self._create_stock_checklist_template()
        ChecklistItemState.objects.create(
            template_item=take,
            content_type=ContentType.objects.get_for_model(Shed),
            object_id=shed.id,
            is_completed=True,
        )

        response = self.client.get(reverse("home"))

        self.assertContains(response, "1/3 done")
        self.assertContains(response, "Photos - Take")
        self.assertContains(response, "Photos - Upload")
        self.assertContains(response, "Done")
        self.assertContains(response, "Open")

    def test_home_checklist_summary_is_read_only(self):
        shed = self._create_shed("LS000104")
        shed.customer_code = "GAGA"
        shed.save(update_fields=["customer_code"])
        self._create_stock_checklist_template()

        self.client.get(reverse("home"))

        self.assertFalse(
            ChecklistTemplateAssignment.objects.filter(object_id=shed.id).exists()
        )
        self.assertEqual(ChecklistItemState.objects.count(), 0)


class InventoryLoadsViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="vis", password="pw")
        self.client.force_login(self.user)

    def _calendar_details(self, calendar_url):
        return parse_qs(urlparse(calendar_url).query)["details"][0]

    def test_default_shows_only_pickup_set_and_not_received(self):
        scheduled = TruckLoad.objects.create(
            year=2025, load_number=1, pickup_date=date(2025, 8, 1)
        )
        received = TruckLoad.objects.create(
            year=2025,
            load_number=2,
            pickup_date=date(2025, 8, 2),
            received_date=date(2025, 8, 5),
        )
        resp = self.client.get(reverse("loads"))
        loads = list(resp.context["truck_loads"])
        self.assertIn(scheduled, loads)
        self.assertNotIn(received, loads)

    def test_scope_all_and_received(self):
        scheduled = TruckLoad.objects.create(
            year=2025, load_number=3, pickup_date=date(2025, 8, 10)
        )
        received = TruckLoad.objects.create(
            year=2025,
            load_number=4,
            pickup_date=date(2025, 8, 11),
            received_date=date(2025, 8, 15),
        )

        resp_all = self.client.get(reverse("loads"), {"scope": "all"})
        self.assertCountEqual(
            list(resp_all.context["truck_loads"]), [scheduled, received]
        )

        resp_recv = self.client.get(reverse("loads"), {"scope": "received"})
        self.assertEqual(list(resp_recv.context["truck_loads"]), [received])

    def test_year_filter(self):
        l2024 = TruckLoad.objects.create(
            year=2024, load_number=1, pickup_date=date(2024, 1, 1)
        )
        l2025 = TruckLoad.objects.create(
            year=2025, load_number=1, pickup_date=date(2025, 1, 1)
        )
        resp = self.client.get(reverse("loads"), {"year": "2024", "scope": "all"})
        loads = list(resp.context["truck_loads"])
        self.assertIn(l2024, loads)
        self.assertNotIn(l2025, loads)

    def test_load_without_sheds_still_visible(self):
        no_sheds = TruckLoad.objects.create(
            year=2025, load_number=10, pickup_date=date(2025, 8, 10)
        )
        with_shed = TruckLoad.objects.create(
            year=2025, load_number=11, pickup_date=date(2025, 8, 11)
        )
        Shed.objects.create(
            serial="S001",
            width="10",
            length="10",
            style="M",
            siding_painted=True,
            siding_color="Black",
            trim_color="Black",
            roofing_color="DBla",
            status="ordd",
            load=with_shed,
        )
        resp = self.client.get(reverse("loads"))
        loads = list(resp.context["truck_loads"])
        self.assertIn(no_sheds, loads)
        self.assertIn(with_shed, loads)

    def test_shed_calendar_details_include_door_location(self):
        load = TruckLoad.objects.create(
            year=2025, load_number=12, pickup_date=date(2025, 8, 12)
        )
        shed = Shed.objects.create(
            serial="S-DOOR",
            customer_code="CUST",
            width="10",
            length="16",
            style="M",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            door_location=Shed.DoorLocation.GABLE,
            status="ordd",
            load=load,
        )

        resp = self.client.get(reverse("loads"))
        load_ctx = list(resp.context["truck_loads"])[0]
        shed_ctx = next(
            context_shed
            for context_shed in load_ctx.shed_set.all()
            if context_shed.pk == shed.pk
        )

        self.assertIn("Door: Gable", self._calendar_details(shed_ctx.elk_calendar_url))
        self.assertIn(
            "Door: Gable", self._calendar_details(shed_ctx.marietta_calendar_url)
        )


class InventoryLoadLengthCalculationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="lenuser", password="pw")
        self.client.force_login(self.user)

    def test_load_header_excludes_contained_items_from_total_length(self):
        load = TruckLoad.objects.create(
            year=2025,
            load_number=33,
            pickup_date=date(2025, 8, 20),
        )
        container_shed = Shed.objects.create(
            serial="S-CONTAINER",
            width="12",
            length="20",
            style="M",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status="ordd",
            load=load,
        )
        Shed.objects.create(
            serial="S-CONTAINED",
            width="8",
            length="12",
            style="M",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status="ordd",
            load=load,
            contained_in_shed=container_shed,
        )

        resp = self.client.get(reverse("loads"))
        load_ctx = list(resp.context["truck_loads"])[0]

        self.assertEqual(load_ctx.elk_calendar_header, "Load: #2025-33 12 wide 20 ft")

    def test_contained_items_still_get_calendar_urls(self):
        load = TruckLoad.objects.create(
            year=2025,
            load_number=34,
            pickup_date=date(2025, 8, 21),
        )
        container_shed = Shed.objects.create(
            serial="S-CONTAINER-2",
            width="12",
            length="20",
            style="M",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status="ordd",
            load=load,
        )
        contained_shed = Shed.objects.create(
            serial="S-CONTAINED-2",
            width="8",
            length="12",
            style="M",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            door_location=Shed.DoorLocation.SIDE,
            status="ordd",
            load=load,
            contained_in_shed=container_shed,
        )

        resp = self.client.get(reverse("loads"))
        load_ctx = list(resp.context["truck_loads"])[0]
        sheds = {shed.serial: shed for shed in load_ctx.shed_set.all()}

        self.assertIsNotNone(sheds[contained_shed.serial].elk_calendar_url)
        self.assertIsNotNone(sheds[contained_shed.serial].marietta_calendar_url)
        details = parse_qs(
            urlparse(sheds[contained_shed.serial].elk_calendar_url).query
        )["details"][0]
        self.assertIn("Door: Side", details)


@override_settings(
    CROSSCUT_CREDENTIAL_ENCRYPTION_KEY="_V-oWUaqFi7Mhm2vNA5fWTyEI21Ni9FlMx7YKvz1R-0=",
    CROSSCUT_DISCOVERY_ENV="production",
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
)
class SellShedViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="testuser", password="testpass")
        self.client.force_login(self.user)
        credential = UserEmailCredential(
            user=self.user,
            sender_email="testuser@greenacres.info",
            is_enabled=True,
        )
        credential.set_app_password("test user app password")
        credential.save()
        self.recipient = "Jacob@greenacres.info"
        RecipientListMember.objects.update_or_create(
            recipient_list=RecipientList.objects.get(slug="sold-shed"),
            email=self.recipient,
            defaults={"name": "Jacob"},
        )
        self.shed = Shed.objects.create(
            serial="LS000100",
            width="12",
            length="20",
            style="M",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status="inv",
        )

    def test_sell_shed_requires_post(self):
        """Selling a shed requires POST method."""
        resp = self.client.get(reverse("sell_shed", args=[self.shed.pk]))
        # Should not allow GET
        self.assertEqual(resp.status_code, 405)

    def test_sell_shed_with_customer_code(self):
        """Shed can be sold with a customer code."""
        resp = self.client.post(
            reverse("sell_shed", args=[self.shed.pk]), {"customer_code": "ABC123"}
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["success"])
        self.assertNotIn("compose_url", data)
        self.assertEqual(data["native_email"]["target"], self.recipient)
        self.assertTrue(data["native_email"]["accepted"])

        self.assertEqual(len(mail.outbox), 1)
        sent = mail.outbox[0]
        self.assertEqual(sent.to, [self.recipient])
        self.assertEqual(sent.from_email, "testuser@greenacres.info")
        self.assertEqual(
            sent.subject,
            f"{self.shed.serial} {self.shed.get_style_display()} "
            f"{self.shed.width}x{self.shed.length}",
        )
        self.assertIn("Size / Style: 12x20 Monterey", sent.body)
        self.assertIn("- Siding: White", sent.body)
        self.assertIn("- Trim: Black", sent.body)
        self.assertIn("- Roof: Dual Black", sent.body)
        self.assertIn("Website Listing: Not on website", sent.body)
        html_body, mimetype = sent.alternatives[0]
        self.assertEqual(mimetype, "text/html")
        self.assertNotIn("Sold Shed Notification", html_body)
        self.assertNotIn(
            "Please update the website and marketing workflow for this sold shed.",
            html_body,
        )
        self.assertNotIn(">Website Listing<", html_body)
        self.assertIn("<th>Serial</th>", html_body)
        self.assertIn("<th>Customer Code</th>", html_body)
        self.assertIn("<th>Size / Style</th>", html_body)
        self.assertIn("<td>LS000100</td>", html_body)
        self.assertIn("<td>ABC123</td>", html_body)
        self.assertIn("<td>12x20 Monterey</td>", html_body)
        self.assertIn("<th>Siding</th>", html_body)
        self.assertIn("<th>Trim</th>", html_body)
        self.assertIn("<th>Roof</th>", html_body)
        self.assertIn("<td>White</td>", html_body)
        self.assertIn("<td>Black</td>", html_body)
        self.assertIn("<td>Dual Black</td>", html_body)

        self.shed.refresh_from_db()
        self.assertEqual(self.shed.status, Shed.Status.SOLD)
        self.assertEqual(self.shed.customer_code, "ABC123")
        messages = [str(message) for message in get_messages(resp.wsgi_request)]
        self.assertIn("Shed LS000100 (ABC123) has been marked sold.", messages)
        self.assertIn(
            f"Sold-shed email sent to {self.recipient}.",
            messages,
        )

    def test_sell_shed_email_includes_website_metadata_when_available(self):
        self.shed.website_url = "https://www.greenacresoutdoor.com/sheds/ls000100/"
        self.shed.website_image_url = (
            "https://www.greenacresoutdoor.com/images/ls000100.jpg"
        )
        self.shed.save()

        resp = self.client.post(
            reverse("sell_shed", args=[self.shed.pk]), {"customer_code": "ABC123"}
        )

        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        sent = mail.outbox[0]
        self.assertIn(
            "Website Listing: https://www.greenacresoutdoor.com/sheds/ls000100/",
            sent.body,
        )
        self.assertIn(
            "Thumbnail: https://www.greenacresoutdoor.com/images/ls000100.jpg",
            sent.body,
        )
        html_body, _mimetype = sent.alternatives[0]
        self.assertIn(
            '<a href="https://www.greenacresoutdoor.com/sheds/ls000100/" class="button">Open Listing</a>',
            html_body,
        )
        self.assertNotIn("Open Website Listing", html_body)
        self.assertEqual(
            html_body.count("https://www.greenacresoutdoor.com/sheds/ls000100/"),
            1,
        )

    def test_sell_shed_normalizes_customer_code_to_uppercase(self):
        """Shed sale customer code should be normalized before save."""
        resp = self.client.post(
            reverse("sell_shed", args=[self.shed.pk]),
            {"customer_code": "  abC123  "},
        )
        self.assertEqual(resp.status_code, 200)

        self.shed.refresh_from_db()
        self.assertEqual(self.shed.customer_code, "ABC123")

    def test_sell_shed_without_customer_code(self):
        """Shed cannot be sold without a customer code (required field)."""
        resp = self.client.post(
            reverse("sell_shed", args=[self.shed.pk]), {"customer_code": ""}
        )
        # Should fail validation
        self.assertEqual(resp.status_code, 400)
        data = resp.json()
        self.assertFalse(data["success"])
        self.assertIn("customer_code", data["errors"])

        # Shed should still be in inventory status
        self.shed.refresh_from_db()
        self.assertEqual(self.shed.status, "inv")

    def test_sell_shed_requires_login(self):
        """Selling a shed requires authentication."""
        self.client.logout()
        resp = self.client.post(
            reverse("sell_shed", args=[self.shed.pk]), {"customer_code": "TEST"}
        )
        # Should redirect to login
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/accounts/login", resp["Location"])

    def test_sell_shed_htmx_success_triggers_sold_event(self):
        """HTMX sell shed POST returns 204 + a sold event on success."""
        resp = self.client.post(
            reverse("sell_shed", args=[self.shed.pk]),
            {"customer_code": "HTMX01"},
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(resp.status_code, 204)
        self.assertIn("HX-Trigger", resp)
        trigger_payload = json.loads(resp["HX-Trigger"])
        self.assertIn("shedSold", trigger_payload)
        self.assertIn("/inventory", trigger_payload["shedSold"]["redirectUrl"])
        self.assertNotIn("openSoldGmail", trigger_payload)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [self.recipient])
        delivery = NotificationDelivery.objects.get(
            event_type=NotificationDelivery.EventType.SHED_SOLD,
            channel=NotificationDelivery.Channel.EMAIL,
        )
        self.assertEqual(delivery.status, NotificationDelivery.Status.SENT)
        self.assertEqual(delivery.target, self.recipient)

        self.shed.refresh_from_db()
        self.assertEqual(self.shed.status, Shed.Status.SOLD)
        messages = [str(message) for message in get_messages(resp.wsgi_request)]
        self.assertIn("Shed LS000100 (HTMX01) has been marked sold.", messages)
        self.assertIn(
            f"Sold-shed email sent to {self.recipient}.",
            messages,
        )

    def test_sell_shed_htmx_validation_error_returns_422_html(self):
        """HTMX sell shed POST returns 422 HTML fragment on validation error."""
        resp = self.client.post(
            reverse("sell_shed", args=[self.shed.pk]),
            {"customer_code": ""},
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(resp.status_code, 422)
        # Response should be HTML (not JSON) containing the form error.
        content = resp.content.decode()
        self.assertNotIn('"success"', content)
        # Shed should remain in inventory.
        self.shed.refresh_from_db()
        self.assertEqual(self.shed.status, "inv")


class CopyShedToOrderViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="testuser", password="testpass")
        self.client.force_login(self.user)
        self.shed = Shed.objects.create(
            serial="LS264001",
            customer_code="GAGA",
            width="12",
            length="20",
            style="M",
            siding_painted=True,
            lp_smart_siding=False,
            siding_color="Whi",
            trim_color="Black",
            window_trim_color="Whi",
            shutter_color="Black",
            door_color="BRed",
            roofing_color="DBla",
            door_location="gable",
            status=Shed.Status.INVENTORY,
            notes="Stock shed note",
            website_url="https://example.com/shed",
            website_image_url="https://example.com/shed.jpg",
        )
        self.option = ShedOption.objects.create(name="Ridge Vent", code="SORV")
        ShedOptionAssignment.objects.create(
            shed=self.shed,
            option=self.option,
            quantity=2,
            note="Centered",
        )

    @patch("inventory.models.timezone.localdate", return_value=date(2026, 6, 1))
    def test_copy_shed_to_order_creates_new_shed_with_options(self, _localdate):
        resp = self.client.post(
            reverse("copy_shed_to_order", args=[self.shed.pk]),
            {"customer_code": "  cust9  "},
        )

        self.assertEqual(resp.status_code, 302)
        new_shed = Shed.objects.exclude(pk=self.shed.pk).get()
        self.assertEqual(resp["Location"], reverse("edit_shed", args=[new_shed.pk]))
        self.assertEqual(new_shed.serial, "LS264002")
        self.assertEqual(new_shed.customer_code, "CUST9")
        self.assertEqual(new_shed.status, Shed.Status.TO_ORDER)
        self.assertEqual(new_shed.width, self.shed.width)
        self.assertEqual(new_shed.length, self.shed.length)
        self.assertEqual(new_shed.style, self.shed.style)
        self.assertEqual(new_shed.siding_color, self.shed.siding_color)
        self.assertEqual(new_shed.trim_color, self.shed.trim_color)
        self.assertEqual(new_shed.roofing_color, self.shed.roofing_color)
        self.assertEqual(new_shed.notes, self.shed.notes)
        self.assertIsNone(new_shed.website_url)
        self.assertIsNone(new_shed.website_image_url)
        self.assertIsNone(new_shed.load)
        self.assertIsNotNone(new_shed.order_date)

        assignment = new_shed.option_links.get()
        self.assertEqual(assignment.option, self.option)
        self.assertEqual(assignment.quantity, 2)
        self.assertEqual(assignment.note, "Centered")

        self.shed.refresh_from_db()
        self.assertEqual(self.shed.status, Shed.Status.INVENTORY)
        self.assertEqual(self.shed.customer_code, "GAGA")

    def test_copy_shed_to_order_requires_customer_code(self):
        resp = self.client.post(
            reverse("copy_shed_to_order", args=[self.shed.pk]),
            {"customer_code": ""},
        )

        self.assertEqual(resp.status_code, 302)
        self.assertEqual(Shed.objects.count(), 1)

    def test_copy_shed_to_order_requires_post(self):
        resp = self.client.get(reverse("copy_shed_to_order", args=[self.shed.pk]))
        self.assertEqual(resp.status_code, 405)

    def test_copy_shed_to_order_requires_login(self):
        self.client.logout()
        resp = self.client.post(
            reverse("copy_shed_to_order", args=[self.shed.pk]),
            {"customer_code": "CUST9"},
        )

        self.assertEqual(resp.status_code, 302)
        self.assertIn("/accounts/login", resp["Location"])
        self.assertEqual(Shed.objects.count(), 1)


class ToOrderLoadAssignmentViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="planner", password="testpass")
        self.client.force_login(self.user)
        self.load = TruckLoad.objects.create(
            year=2026,
            load_number=12,
            pickup_date=date(2026, 9, 4),
        )
        self.shed = Shed.objects.create(
            serial="LOADPLAN1",
            customer_code="CUST1",
            width=Shed.Width.W10,
            length=Shed.Length.L16,
            style=Shed.Style.MONTEREY,
            siding_painted=True,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color="DBla",
            status=Shed.Status.TO_ORDER,
        )

    def test_wishlist_to_order_table_shows_load_column_and_assignment_select(self):
        response = self.client.get(reverse("wishlist"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "<th>Load</th>", html=True)
        self.assertContains(
            response,
            reverse("update_to_order_load", args=[self.shed.pk]),
        )
        self.assertContains(response, "2026 Load #12")
        self.assertContains(response, "Sep 4")

    def test_wishlist_load_choices_include_current_assignment(self):
        received_load = TruckLoad.objects.create(
            year=2026,
            load_number=3,
            pickup_date=date(2026, 8, 1),
            received_date=date(2026, 8, 5),
        )
        self.shed.load = received_load
        self.shed.pickup_date = received_load.pickup_date
        self.shed.save(update_fields=["load", "pickup_date"])

        response = self.client.get(reverse("wishlist"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "2026 Load #3")
        self.assertContains(
            response,
            f'<option value="{received_load.id}" selected>2026 Load #3 - Aug 1</option>',
            html=True,
        )

    def test_post_assigns_to_order_shed_to_selected_load(self):
        response = self.client.post(
            reverse("update_to_order_load", args=[self.shed.pk]),
            {"load": str(self.load.pk)},
        )

        self.assertRedirects(response, f"{reverse('wishlist')}#to-order-stage")
        self.shed.refresh_from_db()
        self.assertEqual(self.shed.load, self.load)
        self.assertEqual(self.shed.pickup_date, self.load.pickup_date)

    def test_post_preserves_current_received_load_assignment(self):
        received_load = TruckLoad.objects.create(
            year=2026,
            load_number=3,
            pickup_date=date(2026, 8, 1),
            received_date=date(2026, 8, 5),
        )
        self.shed.load = received_load
        self.shed.pickup_date = received_load.pickup_date
        self.shed.save(update_fields=["load", "pickup_date"])

        response = self.client.post(
            reverse("update_to_order_load", args=[self.shed.pk]),
            {"load": str(received_load.pk)},
        )

        self.assertRedirects(response, f"{reverse('wishlist')}#to-order-stage")
        self.shed.refresh_from_db()
        self.assertEqual(self.shed.load, received_load)
        self.assertEqual(self.shed.pickup_date, received_load.pickup_date)

    def test_post_rejects_new_received_load_assignment(self):
        received_load = TruckLoad.objects.create(
            year=2026,
            load_number=3,
            pickup_date=date(2026, 8, 1),
            received_date=date(2026, 8, 5),
        )

        response = self.client.post(
            reverse("update_to_order_load", args=[self.shed.pk]),
            {"load": str(received_load.pk)},
        )

        self.assertRedirects(response, f"{reverse('wishlist')}#to-order-stage")
        self.shed.refresh_from_db()
        self.assertIsNone(self.shed.load)

    def test_post_can_clear_to_order_shed_load_assignment(self):
        self.shed.load = self.load
        self.shed.pickup_date = self.load.pickup_date
        self.shed.planner_assigned_deck = "lower"
        self.shed.save()

        response = self.client.post(
            reverse("update_to_order_load", args=[self.shed.pk]), {"load": ""}
        )

        self.assertRedirects(response, f"{reverse('wishlist')}#to-order-stage")
        self.shed.refresh_from_db()
        self.assertIsNone(self.shed.load)
        self.assertIsNone(self.shed.pickup_date)
        self.assertIsNone(self.shed.planner_assigned_deck)

    def test_autosave_reports_result_without_queueing_page_messages(self):
        url = reverse("update_to_order_load", args=[self.shed.pk])
        headers = {"Accept": "application/json"}

        response = self.client.post(url, {"load": self.load.pk}, headers=headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["message"], "Assigned LOADPLAN1 to 2026 Load #12."
        )

        response = self.client.post(url, {"load": "999999"}, headers=headers)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["message"], "Select a valid unreceived load.")

        self.shed.refresh_from_db()
        self.assertEqual(self.shed.load, self.load)
        page = self.client.get(reverse("wishlist"))
        self.assertEqual(list(page.context["messages"]), [])

    def test_post_rejects_non_to_order_shed(self):
        self.shed.status = Shed.Status.WISH_LIST
        self.shed.save(update_fields=["status"])

        response = self.client.post(
            reverse("update_to_order_load", args=[self.shed.pk]),
            {"load": str(self.load.pk)},
        )

        self.assertEqual(response.status_code, 404)
        self.shed.refresh_from_db()
        self.assertIsNone(self.shed.load)


class DeleteShedViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="testuser", password="testpass")
        self.client.force_login(self.user)
        self.shed = Shed.objects.create(
            serial="LS000200",
            width="10",
            length="16",
            style="M",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status="wl",
        )

    def test_delete_shed_requires_post(self):
        """Deleting a shed requires POST method."""
        resp = self.client.get(reverse("delete_shed", args=[self.shed.id]))
        # Should not allow GET
        self.assertEqual(resp.status_code, 405)

    def test_delete_shed_with_post(self):
        """Shed can be deleted with POST request."""
        shed_id = self.shed.id
        resp = self.client.post(reverse("delete_shed", args=[shed_id]))
        # Should redirect after successful deletion
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/inventory/", resp["Location"])

        # Verify shed was deleted
        self.assertFalse(Shed.objects.filter(id=shed_id).exists())

    def test_delete_shed_requires_login(self):
        """Deleting a shed requires authentication."""
        self.client.logout()
        resp = self.client.post(reverse("delete_shed", args=[self.shed.id]))
        # Should redirect to login
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/accounts/login", resp["Location"])

        # Verify shed was not deleted
        self.assertTrue(Shed.objects.filter(id=self.shed.id).exists())


class EditShedDateRegressionTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="editor", password="pass")
        self.client.force_login(self.user)
        self.shed = Shed.objects.create(
            serial="LS000300",
            width="10",
            length="16",
            style="M",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status="inv",
        )

    def _option_formset_management_data(self):
        formset = ShedOptionFormSet(instance=self.shed)
        prefix = formset.prefix
        return {
            f"{prefix}-TOTAL_FORMS": str(formset.total_form_count()),
            f"{prefix}-INITIAL_FORMS": str(formset.initial_form_count()),
            f"{prefix}-MIN_NUM_FORMS": "0",
            f"{prefix}-MAX_NUM_FORMS": "1000",
        }

    def test_edit_shed_post_persists_iso_dates(self):
        post_data = {
            "serial": self.shed.serial,
            "width": self.shed.width,
            "length": self.shed.length,
            "style": self.shed.style,
            "siding_painted": "on",
            "siding_color": self.shed.siding_color,
            "trim_color": self.shed.trim_color,
            "roofing_color": self.shed.roofing_color,
            "status": self.shed.status,
            "order_date": "2025-06-10",
            "pickup_date": "2025-06-15",
        }
        post_data.update(self._option_formset_management_data())

        response = self.client.post(
            reverse("edit_shed", kwargs={"shed_id": self.shed.id}),
            data=post_data,
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.shed.refresh_from_db()
        self.assertEqual(self.shed.order_date, date(2025, 6, 10))
        self.assertEqual(self.shed.pickup_date, date(2025, 6, 15))

    def test_edit_shed_get_displays_html5_date_values(self):
        self.shed.order_date = date(2025, 6, 10)
        self.shed.pickup_date = date(2025, 6, 15)
        self.shed.save(update_fields=["order_date", "pickup_date"])

        response = self.client.get(
            reverse("edit_shed", kwargs={"shed_id": self.shed.id})
        )

        self.assertContains(response, 'name="order_date"')
        self.assertContains(response, 'value="2025-06-10"')
        self.assertContains(response, 'name="pickup_date"')
        self.assertContains(response, 'value="2025-06-15"')

    def test_edit_shed_website_button_links_when_url_exists(self):
        self.shed.website_url = "https://www.greenacresoutdoor.com/sheds/ls000300/"
        self.shed.save(update_fields=["website_url"])

        response = self.client.get(
            reverse("edit_shed", kwargs={"shed_id": self.shed.id})
        )

        self.assertContains(
            response,
            'href="https://www.greenacresoutdoor.com/sheds/ls000300/"',
        )
        self.assertContains(response, 'target="_blank"')
        self.assertContains(response, 'rel="noopener noreferrer"')

    def test_edit_shed_website_button_disables_without_url(self):
        response = self.client.get(
            reverse("edit_shed", kwargs={"shed_id": self.shed.id})
        )

        self.assertContains(response, 'class="btn btn-soft-info disabled"')
        self.assertContains(response, 'aria-disabled="true"')
        self.assertContains(response, 'tabindex="-1"')

    def test_edit_shed_shows_saved_po_product_id_option_comparison(self):
        window = ShedOption.objects.create(name="Window", code="SOW1827")
        ShedOptionAssignment.objects.create(shed=self.shed, option=window)
        ShedOption.objects.create(name="Ridge Vent", code="SORV")
        POShippingShedLink.objects.create(
            shed=self.shed,
            po_number="LS000300",
            normalized_po_number="LS000300",
            parsed_lines=[
                {
                    "ordered": "1.00",
                    "product_code": "SOW1827",
                    "description": "18x27 Window",
                },
                {
                    "ordered": "1.00",
                    "product_code": "SORV",
                    "description": "Ridge Vent",
                },
                {
                    "ordered": "1.00",
                    "product_code": "UNKNOWN",
                    "description": "Mystery Option",
                },
            ],
        )

        response = self.client.get(
            reverse("edit_shed", kwargs={"shed_id": self.shed.id})
        )

        self.assertContains(response, "PO Option Check")
        self.assertContains(response, "Linked PO:")
        self.assertContains(response, "LS000300")
        self.assertContains(response, "SOW1827")
        self.assertContains(response, "Window")
        self.assertContains(response, "On Shed")
        self.assertContains(response, "SORV")
        self.assertContains(response, "Ridge Vent")
        self.assertContains(response, "Missing From Shed")
        self.assertContains(response, "UNKNOWN")
        self.assertContains(response, "No Option Code Match")

    def test_edit_shed_without_po_link_shows_empty_po_option_state(self):
        response = self.client.get(
            reverse("edit_shed", kwargs={"shed_id": self.shed.id})
        )

        self.assertContains(response, "PO Option Check")
        self.assertContains(
            response,
            "No PO shipping PDF has been linked to this shed yet.",
        )

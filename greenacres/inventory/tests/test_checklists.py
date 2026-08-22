from datetime import date

from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from inventory.forms import ShadeStructureForm, ShedForm
from inventory.models import (
    ChecklistItemState,
    ChecklistTemplate,
    ChecklistTemplateAssignment,
    ChecklistVariant,
    ChecklistTemplateItem,
    ExtraLoadItem,
    ShadeStructure,
    Shed,
    TruckLoad,
)

User = get_user_model()


class ChecklistEndpointTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="check-user", password="pw")
        self.client.force_login(self.user)
        self.load = TruckLoad.objects.create(
            year=2026, load_number=1, pickup_date=date(2026, 1, 2)
        )

    def test_shed_checklist_data_creates_persistent_states(self):
        shed = Shed.objects.create(
            serial="LS264001",
            width="10",
            length="16",
            style=Shed.Style.CLASSIC,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
            status=Shed.Status.ORDERED,
            load=self.load,
        )
        template = ChecklistTemplate.objects.create(
            name="Classic Shed QA",
            target_type=ChecklistTemplate.TargetType.SHED,
            category_key=Shed.Style.CLASSIC,
        )
        ChecklistTemplateItem.objects.create(
            template=template, label="Anchors installed", sort_order=1
        )
        ChecklistTemplateItem.objects.create(
            template=template, label="Door adjusted", sort_order=2
        )

        response = self.client.get(reverse("checklist_data", args=["shed", shed.id]))
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["total_count"], 2)
        self.assertEqual(payload["completed_count"], 0)
        self.assertEqual(ChecklistItemState.objects.count(), 2)

        response_2 = self.client.get(reverse("checklist_data", args=["shed", shed.id]))
        self.assertEqual(response_2.status_code, 200)
        self.assertEqual(ChecklistItemState.objects.count(), 2)

    def test_inventory_shed_with_website_url_auto_completes_photo_tasks(self):
        shed = Shed.objects.create(
            serial="LS264010",
            width="10",
            length="16",
            style=Shed.Style.CLASSIC,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
            status=Shed.Status.INVENTORY,
            load=self.load,
            website_url="https://www.greenacresoutdoor.com/sheds/ls264010/",
        )
        template = ChecklistTemplate.objects.create(
            name="Stock Shed Checklist",
            target_type=ChecklistTemplate.TargetType.SHED,
            category_key=Shed.Style.CLASSIC,
        )
        photo_take = ChecklistTemplateItem.objects.create(
            template=template, label="Photos - Take", sort_order=1
        )
        photo_upload = ChecklistTemplateItem.objects.create(
            template=template, label="Photos - Upload", sort_order=2
        )
        details_review = ChecklistTemplateItem.objects.create(
            template=template, label="Details Review", sort_order=3
        )

        response = self.client.get(reverse("checklist_data", args=["shed", shed.id]))

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        states = {
            state.template_item_id: state
            for state in ChecklistItemState.objects.filter(object_id=shed.id)
        }
        self.assertTrue(states[photo_take.id].is_completed)
        self.assertTrue(states[photo_upload.id].is_completed)
        self.assertFalse(states[details_review.id].is_completed)
        self.assertIsNotNone(states[photo_take.id].completed_at)
        self.assertIsNone(states[photo_take.id].completed_by)
        self.assertEqual(payload["completed_count"], 2)

    def test_photo_tasks_are_not_auto_completed_without_inventory_website_match(self):
        template = ChecklistTemplate.objects.create(
            name="Stock Shed Checklist",
            target_type=ChecklistTemplate.TargetType.SHED,
            category_key=Shed.Style.CLASSIC,
        )
        ChecklistTemplateItem.objects.create(
            template=template, label="Photos - Upload", sort_order=1
        )

        cases = [
            ("LS264011", Shed.Status.INVENTORY, None),
            (
                "LS264012",
                Shed.Status.ORDERED,
                "https://www.greenacresoutdoor.com/sheds/ls264012/",
            ),
        ]
        for serial, status, website_url in cases:
            with self.subTest(serial=serial):
                shed = Shed.objects.create(
                    serial=serial,
                    width="10",
                    length="16",
                    style=Shed.Style.CLASSIC,
                    siding_color=Shed.Color.WHITE,
                    trim_color=Shed.Color.BLACK,
                    roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
                    status=status,
                    load=self.load,
                    website_url=website_url,
                )

                response = self.client.get(
                    reverse("checklist_data", args=["shed", shed.id])
                )

                self.assertEqual(response.status_code, 200)
                state = ChecklistItemState.objects.get(object_id=shed.id)
                self.assertFalse(state.is_completed)
                self.assertIsNone(state.completed_at)

    def test_toggle_endpoint_updates_completion_and_user(self):
        structure = ShadeStructure.objects.create(
            serial="CL264001",
            width="12",
            length="16",
            structure_style=ShadeStructure.StructureStyle.PAVILION,
            shape=ShadeStructure.Shape.RECTANGLE,
            load=self.load,
        )
        template = ChecklistTemplate.objects.create(
            name="Pavilion Checklist",
            target_type=ChecklistTemplate.TargetType.SHADE_STRUCTURE,
            category_key=ShadeStructure.StructureStyle.PAVILION,
        )
        item = ChecklistTemplateItem.objects.create(
            template=template, label="Posts secured", sort_order=1
        )

        self.client.get(
            reverse("checklist_data", args=["shade_structure", structure.id])
        )
        toggle_url = reverse(
            "checklist_toggle", args=["shade_structure", structure.id, item.id]
        )

        first = self.client.post(toggle_url)
        self.assertEqual(first.status_code, 200)
        self.assertTrue(first.json()["is_completed"])

        state = ChecklistItemState.objects.get(template_item=item)
        self.assertTrue(state.is_completed)
        self.assertEqual(state.completed_by, self.user)
        self.assertIsNotNone(state.completed_at)

        second = self.client.post(toggle_url)
        self.assertEqual(second.status_code, 200)
        state.refresh_from_db()
        self.assertFalse(state.is_completed)
        self.assertIsNone(state.completed_by)
        self.assertIsNone(state.completed_at)

    def test_extra_load_item_category_maps_to_category_template(self):
        extra = ExtraLoadItem.objects.create(
            name="Patio Set",
            category=ExtraLoadItem.Category.FURNITURE,
            width="10",
            length="8",
            load=self.load,
        )
        template = ChecklistTemplate.objects.create(
            name="Furniture Checklist",
            target_type=ChecklistTemplate.TargetType.EXTRA_LOAD_ITEM,
            category_key=ExtraLoadItem.Category.FURNITURE,
        )
        ChecklistTemplateItem.objects.create(
            template=template, label="Wrapped", sort_order=1
        )

        response = self.client.get(
            reverse("checklist_data", args=["extra_load_item", extra.id])
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["template_names"], ["Furniture Checklist"])
        self.assertEqual(payload["total_count"], 1)

    def test_extra_load_item_uses_matching_checklist_type_template(self):
        extra = ExtraLoadItem.objects.create(
            name="Patio Premium",
            category=ExtraLoadItem.Category.FURNITURE,
            checklist_type=ChecklistVariant.STOCK_SHED,
            load=self.load,
        )
        default_template = ChecklistTemplate.objects.create(
            name="Furniture Ordered",
            target_type=ChecklistTemplate.TargetType.EXTRA_LOAD_ITEM,
            category_key=ExtraLoadItem.Category.FURNITURE,
            checklist_type=ChecklistVariant.ORDERED_SHED,
        )
        premium_template = ChecklistTemplate.objects.create(
            name="Furniture Stock",
            target_type=ChecklistTemplate.TargetType.EXTRA_LOAD_ITEM,
            category_key=ExtraLoadItem.Category.FURNITURE,
            checklist_type=ChecklistVariant.STOCK_SHED,
        )
        ChecklistTemplateItem.objects.create(
            template=default_template, label="Ordered step", sort_order=1
        )
        ChecklistTemplateItem.objects.create(
            template=premium_template, label="Stock step", sort_order=1
        )

        response = self.client.get(
            reverse("checklist_data", args=["extra_load_item", extra.id])
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()

        self.assertEqual(payload["template_names"], ["Furniture Stock"])
        self.assertEqual(payload["total_count"], 1)
        self.assertEqual(payload["items"][0]["label"], "Stock step")


class ChecklistVariantValidationTests(TestCase):
    def test_model_choices_reject_invalid_checklist_variant(self):
        shed = Shed(
            serial="LS264333",
            width="10",
            length="12",
            style=Shed.Style.CLASSIC,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
            status=Shed.Status.ORDERED,
            checklist_type="vip",
        )

        with self.assertRaises(ValidationError):
            shed.full_clean()

    def test_model_choices_accept_valid_variants(self):
        template = ChecklistTemplate(
            name="Template",
            target_type=ChecklistTemplate.TargetType.SHED,
            category_key=Shed.Style.CLASSIC,
            checklist_type=ChecklistVariant.STOCK_SHED,
        )

        template.full_clean()

    def test_forms_render_checklist_variant_as_select(self):
        shed_form = ShedForm()
        shade_form = ShadeStructureForm()

        self.assertEqual(
            shed_form.fields["checklist_type"].widget.__class__.__name__, "Select"
        )
        self.assertEqual(
            shade_form.fields["checklist_type"].widget.__class__.__name__, "Select"
        )


class ChecklistTemplateRenderingTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="viewer", password="pw")
        self.client.force_login(self.user)

    def test_loads_page_renders_checklist_panels(self):
        load = TruckLoad.objects.create(
            year=2026, load_number=2, pickup_date=date(2026, 2, 3)
        )
        shed = Shed.objects.create(
            serial="LS264099",
            width="10",
            length="12",
            style=Shed.Style.CLASSIC,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
            status=Shed.Status.ORDERED,
            load=load,
        )
        ShadeStructure.objects.create(
            serial="CL264099",
            width="10",
            length="10",
            structure_style=ShadeStructure.StructureStyle.PAVILION,
            shape=ShadeStructure.Shape.RECTANGLE,
            load=load,
        )
        ExtraLoadItem.objects.create(name="Outdoor Chairs", load=load)

        response = self.client.get(reverse("loads"))
        # Checklist panels are now loaded lazily via HTMX hx-get fragments.
        self.assertContains(
            response,
            f"/inventory/checklists/shed/{shed.id}/panel/",
            html=False,
        )
        self.assertContains(
            response, "/inventory/checklists/shade_structure/", html=False
        )
        self.assertContains(
            response, "/inventory/checklists/extra_load_item/", html=False
        )


class ChecklistDashboardTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="dash-user", password="pw")
        self.client.force_login(self.user)
        self.load = TruckLoad.objects.create(
            year=2026, load_number=8, pickup_date=date(2026, 3, 4)
        )
        self.shed = Shed.objects.create(
            serial="LS264700",
            width="10",
            length="16",
            style=Shed.Style.CLASSIC,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
            status=Shed.Status.ORDERED,
            load=self.load,
        )
        template = ChecklistTemplate.objects.create(
            name="Classic Shed QA",
            target_type=ChecklistTemplate.TargetType.SHED,
            category_key=Shed.Style.CLASSIC,
        )
        self.item_one = ChecklistTemplateItem.objects.create(
            template=template, label="Anchors installed", sort_order=1
        )
        self.item_two = ChecklistTemplateItem.objects.create(
            template=template, label="Door adjusted", sort_order=2
        )

    def test_checklists_page_renders_dashboard_without_inventory_sections(self):
        response = self.client.get(reverse("checklists"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Global Checklists")
        self.assertContains(response, self.shed.serial)
        self.assertContains(response, 'hx-include="this"', count=2)
        self.assertNotContains(response, 'id="to-order-stage"')
        checklist_content = response.content.decode().split(
            '<div class="container py-4">', 1
        )[1]
        self.assertNotIn("To Order", checklist_content)
        self.assertNotContains(response, "Download Inventory Report")

    def test_set_item_endpoint_updates_single_item_and_returns_row_fragment(self):
        self.client.get(reverse("checklist_data", args=["shed", self.shed.id]))
        response = self.client.post(
            reverse(
                "checklist_set_item", args=["shed", self.shed.id, self.item_one.id]
            ),
            {"is_completed": "true"},
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "1/2")

        state = ChecklistItemState.objects.get(
            template_item=self.item_one, object_id=self.shed.id
        )
        self.assertTrue(state.is_completed)

    def test_set_item_endpoint_clears_item_when_checkbox_is_unchecked(self):
        self.client.get(reverse("checklist_data", args=["shed", self.shed.id]))
        ChecklistItemState.objects.update_or_create(
            template_item=self.item_one,
            content_type=ContentType.objects.get_for_model(Shed),
            object_id=self.shed.id,
            defaults={"is_completed": True},
        )

        response = self.client.post(
            reverse(
                "checklist_set_item", args=["shed", self.shed.id, self.item_one.id]
            ),
            {},
            HTTP_HX_REQUEST="true",
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "0/2")
        state = ChecklistItemState.objects.get(
            template_item=self.item_one, object_id=self.shed.id
        )
        self.assertFalse(state.is_completed)

    def test_bulk_update_updates_only_selected_items(self):
        self.client.get(reverse("checklist_data", args=["shed", self.shed.id]))
        response = self.client.post(
            reverse("checklist_bulk_update"),
            {
                "target_type": "shed",
                "object_id": str(self.shed.id),
                "bulk_state": "true",
                "item_ids": [str(self.item_one.id)],
            },
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "1/2")

        one = ChecklistItemState.objects.get(
            template_item=self.item_one, object_id=self.shed.id
        )
        two = ChecklistItemState.objects.get(
            template_item=self.item_two, object_id=self.shed.id
        )
        self.assertTrue(one.is_completed)
        self.assertFalse(two.is_completed)

    def test_checklist_row_invalid_target_returns_400_json(self):
        response = self.client.get(
            reverse("checklist_row", args=["invalid", self.shed.id])
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"error": "Invalid checklist target."})

    def test_checklist_row_missing_object_returns_404_json(self):
        response = self.client.get(reverse("checklist_row", args=["shed", 999999]))
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json(), {"error": "Checklist object not found."})

    def test_checklist_set_item_invalid_target_returns_400_json(self):
        response = self.client.post(
            reverse(
                "checklist_set_item", args=["invalid", self.shed.id, self.item_one.id]
            ),
            {"is_completed": "true"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"error": "Invalid checklist target."})

    def test_checklist_set_item_missing_object_returns_404_json(self):
        response = self.client.post(
            reverse("checklist_set_item", args=["shed", 999999, self.item_one.id]),
            {"is_completed": "true"},
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json(), {"error": "Checklist object not found."})

    def test_checklist_set_item_non_template_item_returns_400_json(self):
        other_template = ChecklistTemplate.objects.create(
            name="Barn Shed QA",
            target_type=ChecklistTemplate.TargetType.SHED,
            category_key=Shed.Style.DUTCH_BARN,
        )
        other_item = ChecklistTemplateItem.objects.create(
            template=other_template, label="Barn step", sort_order=1
        )

        response = self.client.post(
            reverse("checklist_set_item", args=["shed", self.shed.id, other_item.id]),
            {"is_completed": "true"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json(), {"error": "Checklist item not configured for this object."}
        )

    def test_checklist_bulk_update_invalid_target_returns_400_json(self):
        response = self.client.post(
            reverse("checklist_bulk_update"),
            {
                "target_type": "invalid",
                "object_id": str(self.shed.id),
                "bulk_state": "true",
                "item_ids": [str(self.item_one.id)],
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"error": "Invalid checklist target."})

    def test_checklist_bulk_update_missing_object_returns_404_json(self):
        response = self.client.post(
            reverse("checklist_bulk_update"),
            {
                "target_type": "shed",
                "object_id": "999999",
                "bulk_state": "true",
                "item_ids": [str(self.item_one.id)],
            },
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json(), {"error": "Checklist object not found."})

    def test_checklist_bulk_update_non_template_item_returns_400_json(self):
        other_template = ChecklistTemplate.objects.create(
            name="Barn Shed QA",
            target_type=ChecklistTemplate.TargetType.SHED,
            category_key=Shed.Style.DUTCH_BARN,
        )
        other_item = ChecklistTemplateItem.objects.create(
            template=other_template, label="Barn step", sort_order=1
        )

        response = self.client.post(
            reverse("checklist_bulk_update"),
            {
                "target_type": "shed",
                "object_id": str(self.shed.id),
                "bulk_state": "true",
                "item_ids": [str(other_item.id)],
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json(), {"error": "Checklist item not configured for this object."}
        )


class ChecklistPanelFragmentTests(TestCase):
    """Tests for the compact HTMX checklist panel endpoints."""

    def setUp(self):
        self.user = User.objects.create_user(username="panel-user", password="pw")
        self.client.force_login(self.user)
        self.load = TruckLoad.objects.create(
            year=2026, load_number=10, pickup_date=date(2026, 5, 1)
        )
        self.shed = Shed.objects.create(
            serial="LS264800",
            width="10",
            length="16",
            style=Shed.Style.CLASSIC,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
            status=Shed.Status.ORDERED,
            load=self.load,
        )
        template = ChecklistTemplate.objects.create(
            name="Panel QA",
            target_type=ChecklistTemplate.TargetType.SHED,
            category_key=Shed.Style.CLASSIC,
        )
        self.item = ChecklistTemplateItem.objects.create(
            template=template, label="Panel step", sort_order=1
        )

    def test_panel_fragment_get_returns_200(self):
        response = self.client.get(
            reverse("checklist_panel_fragment", args=["shed", self.shed.id])
        )
        self.assertEqual(response.status_code, 200)

    def test_panel_fragment_contains_checklist_items(self):
        response = self.client.get(
            reverse("checklist_panel_fragment", args=["shed", self.shed.id])
        )
        self.assertContains(response, "Panel step")

    def test_panel_fragment_invalid_target_returns_400(self):
        response = self.client.get(
            reverse("checklist_panel_fragment", args=["invalid", self.shed.id])
        )
        self.assertEqual(response.status_code, 400)

    def test_panel_fragment_missing_object_returns_404(self):
        response = self.client.get(
            reverse("checklist_panel_fragment", args=["shed", 999999])
        )
        self.assertEqual(response.status_code, 404)

    def test_panel_toggle_marks_item_complete(self):
        response = self.client.post(
            reverse(
                "checklist_panel_toggle", args=["shed", self.shed.id, self.item.id]
            ),
            {"is_completed": "true"},
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(response.status_code, 200)
        state = ChecklistItemState.objects.get(
            template_item=self.item, object_id=self.shed.id
        )
        self.assertTrue(state.is_completed)

    def test_panel_toggle_marks_item_incomplete(self):
        # First mark complete
        ChecklistItemState.objects.create(
            template_item=self.item,
            content_type=ContentType.objects.get_for_model(Shed),
            object_id=self.shed.id,
            is_completed=True,
        )
        response = self.client.post(
            reverse(
                "checklist_panel_toggle", args=["shed", self.shed.id, self.item.id]
            ),
            {},  # no is_completed → desired_state=False
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(response.status_code, 200)
        state = ChecklistItemState.objects.get(
            template_item=self.item, object_id=self.shed.id
        )
        self.assertFalse(state.is_completed)

    def test_panel_toggle_returns_html_fragment(self):
        response = self.client.post(
            reverse(
                "checklist_panel_toggle", args=["shed", self.shed.id, self.item.id]
            ),
            {"is_completed": "true"},
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(response.status_code, 200)
        # Response should contain the panel HTML, not JSON.
        content = response.content.decode()
        self.assertIn("checklist-panel-htmx", content)
        self.assertIn("Panel step", content)

    def test_panel_fragment_no_checklist_shows_placeholder(self):
        # Shed with no assigned template shows "No checklist configured".
        bare_shed = Shed.objects.create(
            serial="LS264801",
            width="10",
            length="12",
            style=Shed.Style.DUTCH_BARN,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
            status=Shed.Status.ORDERED,
            load=self.load,
        )
        response = self.client.get(
            reverse("checklist_panel_fragment", args=["shed", bare_shed.id])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No checklist configured")


class GagaChecklistAutoAssignmentTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="gaga-user", password="pw")
        self.client.force_login(self.user)
        self.load = TruckLoad.objects.create(
            year=2026, load_number=9, pickup_date=date(2026, 4, 1)
        )
        self.stock_template = ChecklistTemplate.objects.create(
            name="Stock Shed",
            target_type=ChecklistTemplate.TargetType.SHED,
            category_key=Shed.Style.CLASSIC,
            checklist_type=ChecklistVariant.STOCK_SHED,
        )
        self.build_template = ChecklistTemplate.objects.create(
            name="Build On Site",
            target_type=ChecklistTemplate.TargetType.SHED,
            category_key=Shed.Style.CLASSIC,
            checklist_type=ChecklistVariant.BUILD_ON_SITE,
        )
        ChecklistTemplateItem.objects.create(
            template=self.stock_template, label="Stock step", sort_order=1
        )
        ChecklistTemplateItem.objects.create(
            template=self.build_template, label="Build step", sort_order=1
        )

    def _make_shed(self, serial, customer_code=None):
        return Shed.objects.create(
            serial=serial,
            width="10",
            length="16",
            style=Shed.Style.CLASSIC,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
            status=Shed.Status.ORDERED,
            load=self.load,
            customer_code=customer_code,
        )

    def test_gaga_shed_auto_assigns_stock_shed_template(self):
        shed = self._make_shed("LS264901", customer_code="GAGA")
        response = self.client.get(reverse("checklist_data", args=["shed", shed.id]))
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn("Stock Shed", payload["template_names"])
        self.assertTrue(
            ChecklistTemplateAssignment.objects.filter(
                template=self.stock_template,
                object_id=shed.id,
            ).exists()
        )

    def test_non_gaga_shed_does_not_auto_assign_stock_shed_template(self):
        shed = self._make_shed("LS264902", customer_code="CUST01")
        response = self.client.get(reverse("checklist_data", args=["shed", shed.id]))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            ChecklistTemplateAssignment.objects.filter(
                template=self.stock_template,
                object_id=shed.id,
            ).exists()
        )

    def test_gaga_shed_without_customer_code_does_not_auto_assign_stock_shed(self):
        shed = self._make_shed("LS264903", customer_code=None)
        response = self.client.get(reverse("checklist_data", args=["shed", shed.id]))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            ChecklistTemplateAssignment.objects.filter(
                template=self.stock_template,
                object_id=shed.id,
            ).exists()
        )


class ChecklistAssignmentTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="assign-user", password="pw")
        self.client.force_login(self.user)
        self.shed = Shed.objects.create(
            serial="LS264811",
            width="10",
            length="16",
            style=Shed.Style.CLASSIC,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.CHARCOAL_GRAY,
            status=Shed.Status.ORDERED,
        )
        self.template_a = ChecklistTemplate.objects.create(
            name="Ordered Shed Checklist",
            target_type=ChecklistTemplate.TargetType.SHED,
            category_key=Shed.Style.CLASSIC,
            checklist_type=ChecklistVariant.ORDERED_SHED,
        )
        self.template_b = ChecklistTemplate.objects.create(
            name="Build On Site Checklist",
            target_type=ChecklistTemplate.TargetType.SHED,
            category_key=Shed.Style.CLASSIC,
            checklist_type=ChecklistVariant.BUILD_ON_SITE,
        )
        self.template_a_item = ChecklistTemplateItem.objects.create(
            template=self.template_a, label="Ordered Step", sort_order=1
        )
        self.template_b_item = ChecklistTemplateItem.objects.create(
            template=self.template_b, label="Build Step", sort_order=1
        )

    def test_assignment_dropdown_shows_human_readable_template_labels(self):
        response = self.client.get(reverse("checklists"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Ordered Shed Checklist (Ordered Shed)")
        self.assertContains(response, "Build On Site Checklist (Build On Site)")
        # Raw type value should not appear as visible text (it may appear as a form value attribute)
        self.assertNotIn(">ordered_shed<", response.content.decode())

    def test_manual_template_assignment_endpoint_assigns_and_renders_row(self):
        response = self.client.post(
            reverse("checklist_assign_template", args=["shed", self.shed.id]),
            {"template_id": str(self.template_a.id)},
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            ChecklistTemplateAssignment.objects.filter(
                template=self.template_a,
                object_id=self.shed.id,
            ).exists()
        )
        self.assertContains(response, "Ordered Shed Checklist")

    def test_manual_template_removal_endpoint_unassigns_template(self):
        ChecklistTemplateAssignment.objects.create(
            template=self.template_a,
            content_type=ContentType.objects.get_for_model(Shed),
            object_id=self.shed.id,
            created_by=self.user,
        )

        response = self.client.post(
            reverse(
                "checklist_remove_template",
                args=["shed", self.shed.id, self.template_a.id],
            ),
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            ChecklistTemplateAssignment.objects.filter(
                template=self.template_a,
                object_id=self.shed.id,
            ).exists()
        )

    def test_checklist_detail_renders_full_item_checklist(self):
        self.client.post(
            reverse("checklist_assign_template", args=["shed", self.shed.id]),
            {"template_id": str(self.template_a.id)},
        )
        self.client.post(
            reverse("checklist_assign_template", args=["shed", self.shed.id]),
            {"template_id": str(self.template_b.id)},
        )

        response = self.client.get(
            reverse("checklist_detail", args=["shed", self.shed.id])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Ordered Step")
        self.assertContains(response, "Build Step")

    def test_dashboard_filters_open_rows_by_default(self):
        self.client.post(
            reverse("checklist_assign_template", args=["shed", self.shed.id]),
            {"template_id": str(self.template_a.id)},
        )
        response = self.client.get(reverse("checklists"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.shed.serial)

    def test_dashboard_hides_fully_completed_rows_by_default(self):
        self.client.post(
            reverse("checklist_assign_template", args=["shed", self.shed.id]),
            {"template_id": str(self.template_a.id)},
        )
        ChecklistItemState.objects.update_or_create(
            template_item=self.template_a_item,
            content_type=ContentType.objects.get_for_model(Shed),
            object_id=self.shed.id,
            defaults={"is_completed": True},
        )

        response = self.client.get(reverse("checklists"))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, self.shed.serial)
        self.assertFalse(response.context["selected_show_completed"])

    def test_dashboard_show_completed_toggle_includes_fully_completed_rows(self):
        self.client.post(
            reverse("checklist_assign_template", args=["shed", self.shed.id]),
            {"template_id": str(self.template_a.id)},
        )
        ChecklistItemState.objects.update_or_create(
            template_item=self.template_a_item,
            content_type=ContentType.objects.get_for_model(Shed),
            object_id=self.shed.id,
            defaults={"is_completed": True},
        )

        response = self.client.get(reverse("checklists"), {"show_completed": "1"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.shed.serial)
        self.assertTrue(response.context["selected_show_completed"])

    def test_dashboard_step_filter_matches_labels(self):
        self.client.post(
            reverse("checklist_assign_template", args=["shed", self.shed.id]),
            {"template_id": str(self.template_a.id)},
        )
        response = self.client.get(reverse("checklists"), {"step": "Ordered"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.shed.serial)

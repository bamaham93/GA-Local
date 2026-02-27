from datetime import date

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from inventory.forms import ShadeStructureForm, ShedForm
from inventory.models import (
    ChecklistItemState,
    ChecklistTemplate,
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
        self.load = TruckLoad.objects.create(year=2026, load_number=1, pickup_date=date(2026, 1, 2))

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
        ChecklistTemplateItem.objects.create(template=template, label="Anchors installed", sort_order=1)
        ChecklistTemplateItem.objects.create(template=template, label="Door adjusted", sort_order=2)

        response = self.client.get(reverse("checklist_data", args=["shed", shed.id]))
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["total_count"], 2)
        self.assertEqual(payload["completed_count"], 0)
        self.assertEqual(ChecklistItemState.objects.count(), 2)

        response_2 = self.client.get(reverse("checklist_data", args=["shed", shed.id]))
        self.assertEqual(response_2.status_code, 200)
        self.assertEqual(ChecklistItemState.objects.count(), 2)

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
        item = ChecklistTemplateItem.objects.create(template=template, label="Posts secured", sort_order=1)

        self.client.get(reverse("checklist_data", args=["shade_structure", structure.id]))
        toggle_url = reverse("checklist_toggle", args=["shade_structure", structure.id, item.id])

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
        ChecklistTemplateItem.objects.create(template=template, label="Wrapped", sort_order=1)

        response = self.client.get(reverse("checklist_data", args=["extra_load_item", extra.id]))
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["template_name"], "Furniture Checklist")
        self.assertEqual(payload["total_count"], 1)
    def test_extra_load_item_uses_matching_checklist_type_template(self):
        extra = ExtraLoadItem.objects.create(
            name="Patio Premium",
            category=ExtraLoadItem.Category.FURNITURE,
            checklist_type=ChecklistVariant.PREMIUM,
            load=self.load,
        )
        default_template = ChecklistTemplate.objects.create(
            name="Furniture Default",
            target_type=ChecklistTemplate.TargetType.EXTRA_LOAD_ITEM,
            category_key=ExtraLoadItem.Category.FURNITURE,
            checklist_type=ChecklistVariant.DEFAULT,
        )
        premium_template = ChecklistTemplate.objects.create(
            name="Furniture Premium",
            target_type=ChecklistTemplate.TargetType.EXTRA_LOAD_ITEM,
            category_key=ExtraLoadItem.Category.FURNITURE,
            checklist_type=ChecklistVariant.PREMIUM,
        )
        ChecklistTemplateItem.objects.create(template=default_template, label="Default step", sort_order=1)
        ChecklistTemplateItem.objects.create(template=premium_template, label="Premium step", sort_order=1)

        response = self.client.get(reverse("checklist_data", args=["extra_load_item", extra.id]))
        self.assertEqual(response.status_code, 200)
        payload = response.json()

        self.assertEqual(payload["template_name"], "Furniture Premium")
        self.assertEqual(payload["total_count"], 1)
        self.assertEqual(payload["items"][0]["label"], "Premium step")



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
            checklist_type=ChecklistVariant.PREMIUM,
        )

        template.full_clean()

    def test_forms_render_checklist_variant_as_select(self):
        shed_form = ShedForm()
        shade_form = ShadeStructureForm()

        self.assertEqual(shed_form.fields["checklist_type"].widget.__class__.__name__, "Select")
        self.assertEqual(shade_form.fields["checklist_type"].widget.__class__.__name__, "Select")


class ChecklistTemplateRenderingTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="viewer", password="pw")
        self.client.force_login(self.user)

    def test_loads_page_renders_checklist_panels(self):
        load = TruckLoad.objects.create(year=2026, load_number=2, pickup_date=date(2026, 2, 3))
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
        self.assertContains(
            response,
            f'data-checklist-target="shed" data-checklist-object-id="{shed.id}"',
            html=False,
        )
        self.assertContains(response, 'data-checklist-target="shade_structure"', html=False)
        self.assertContains(response, 'data-checklist-target="extra_load_item"', html=False)


class ChecklistDashboardTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="dash-user", password="pw")
        self.client.force_login(self.user)
        self.load = TruckLoad.objects.create(year=2026, load_number=8, pickup_date=date(2026, 3, 4))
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
        self.item_one = ChecklistTemplateItem.objects.create(template=template, label="Anchors installed", sort_order=1)
        self.item_two = ChecklistTemplateItem.objects.create(template=template, label="Door adjusted", sort_order=2)

    def test_checklists_page_renders_dashboard_without_inventory_sections(self):
        response = self.client.get(reverse("checklists"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Global Checklists")
        self.assertContains(response, self.shed.serial)
        self.assertNotContains(response, "To Order")
        self.assertNotContains(response, "Download Inventory Report")

    def test_set_item_endpoint_updates_single_item_and_returns_row_fragment(self):
        self.client.get(reverse("checklist_data", args=["shed", self.shed.id]))
        response = self.client.post(
            reverse("checklist_set_item", args=["shed", self.shed.id, self.item_one.id]),
            {"is_completed": "true"},
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "1/2")

        state = ChecklistItemState.objects.get(template_item=self.item_one, object_id=self.shed.id)
        self.assertTrue(state.is_completed)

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

        one = ChecklistItemState.objects.get(template_item=self.item_one, object_id=self.shed.id)
        two = ChecklistItemState.objects.get(template_item=self.item_two, object_id=self.shed.id)
        self.assertTrue(one.is_completed)
        self.assertFalse(two.is_completed)


class ShadeStructureChecklistTypeFlowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="shade-check-user", password="pw")
        self.client.force_login(self.user)

    def _base_payload(self, **overrides):
        payload = {
            "serial": "",
            "customer_code": "",
            "order_date": "",
            "checklist_type": "default",
            "width": "12",
            "length": "16",
            "structure_style": ShadeStructure.StructureStyle.PAVILION,
            "shape": ShadeStructure.Shape.RECTANGLE,
            "kit": "",
            "kit_width": "",
            "kit_length": "",
            "load": "",
        }
        payload.update(overrides)
        return payload

    def test_add_shade_structure_post_persists_checklist_type(self):
        response = self.client.post(
            reverse("add_shade_structure"),
            data=self._base_payload(checklist_type="premium"),
        )

        self.assertEqual(response.status_code, 302)
        structure = ShadeStructure.objects.get()
        self.assertEqual(structure.checklist_type, "premium")

    def test_edit_shade_structure_post_updates_checklist_type(self):
        structure = ShadeStructure.objects.create(
            serial="CL264111",
            width="12",
            length="16",
            structure_style=ShadeStructure.StructureStyle.PAVILION,
            shape=ShadeStructure.Shape.RECTANGLE,
            checklist_type="default",
        )

        response = self.client.post(
            reverse("edit_shade_structure", args=[structure.id]),
            data=self._base_payload(serial=structure.serial, checklist_type="premium"),
        )

        self.assertEqual(response.status_code, 302)
        structure.refresh_from_db()
        self.assertEqual(structure.checklist_type, "premium")

    def test_checklist_data_uses_matching_variant_after_form_update(self):
        structure = ShadeStructure.objects.create(
            serial="CL264222",
            width="12",
            length="16",
            structure_style=ShadeStructure.StructureStyle.PAVILION,
            shape=ShadeStructure.Shape.RECTANGLE,
            checklist_type="default",
        )
        default_template = ChecklistTemplate.objects.create(
            name="Pavilion Default",
            target_type=ChecklistTemplate.TargetType.SHADE_STRUCTURE,
            category_key=ShadeStructure.StructureStyle.PAVILION,
            checklist_type="default",
        )
        premium_template = ChecklistTemplate.objects.create(
            name="Pavilion Premium",
            target_type=ChecklistTemplate.TargetType.SHADE_STRUCTURE,
            category_key=ShadeStructure.StructureStyle.PAVILION,
            checklist_type="premium",
        )
        ChecklistTemplateItem.objects.create(
            template=default_template,
            label="Default pavilion step",
            sort_order=1,
        )
        ChecklistTemplateItem.objects.create(
            template=premium_template,
            label="Premium pavilion step",
            sort_order=1,
        )

        edit_response = self.client.post(
            reverse("edit_shade_structure", args=[structure.id]),
            data=self._base_payload(serial=structure.serial, checklist_type="premium"),
        )
        self.assertEqual(edit_response.status_code, 302)

        checklist_response = self.client.get(
            reverse("checklist_data", args=["shade_structure", structure.id])
        )
        self.assertEqual(checklist_response.status_code, 200)

        payload = checklist_response.json()
        self.assertEqual(payload["template_name"], "Pavilion Premium")
        self.assertEqual(payload["total_count"], 1)
        self.assertEqual(payload["items"][0]["label"], "Premium pavilion step")

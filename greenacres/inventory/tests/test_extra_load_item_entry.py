from datetime import date

from accounts.models import UserProfile
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from inventory.forms import ExtraLoadItemForm, ShadeStructureForm, ShedForm
from inventory.models import ChecklistVariant, ExtraLoadItem, Shed, TruckLoad
from leadtime.models import Manufacturer
from stores.models import Store

User = get_user_model()


class ExtraLoadItemFormTests(TestCase):
    def test_form_exposes_expected_fields_and_defaults(self):
        form = ExtraLoadItemForm()

        self.assertIn("name", form.fields)
        self.assertIn("customer_code", form.fields)
        self.assertIn("contained_in_sheds", form.fields)
        self.assertEqual(
            form.fields["checklist_type"].initial, ChecklistVariant.ORDERED_SHED
        )
        self.assertEqual(form.fields["name"].widget.attrs.get("class"), "form-control")
        self.assertEqual(
            form.fields["customer_code"].widget.attrs.get("class"), "form-control"
        )

    def test_forms_exclude_inactive_vendors_for_new_work_and_retain_history(self):
        active = Manufacturer.objects.create(code="FORMACTIVE", name="Active Vendor")
        inactive = Manufacturer.objects.create(
            code="FORMINACT", name="Inactive Vendor", active=False
        )

        new_shed_form = ShedForm()
        new_choice_ids = set(new_shed_form.fields["manufacturer"].queryset.values_list("id", flat=True))
        self.assertIn(active.id, new_choice_ids)
        self.assertNotIn(inactive.id, new_choice_ids)
        self.assertIn("manufacturer", ShadeStructureForm().fields)
        self.assertIn("manufacturer", ExtraLoadItemForm().fields)

        historical_shed = Shed.objects.create(
            serial="INACTIVE-MFR",
            width="10",
            length="12",
            style="M",
            siding_painted=True,
            siding_color="Black",
            trim_color="Black",
            roofing_color="DBla",
            status=Shed.Status.ORDERED,
            manufacturer=inactive,
        )
        historical_choice_ids = set(
            ShedForm(instance=historical_shed)
            .fields["manufacturer"]
            .queryset.values_list("id", flat=True)
        )
        self.assertIn(inactive.id, historical_choice_ids)


class AddExtraLoadItemViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="extraitemuser")
        self.client.force_login(self.user)
        self.store, _ = Store.objects.get_or_create(name="Marietta", code="marietta")
        UserProfile.objects.create(user=self.user, default_store=self.store)
        self.load = TruckLoad.objects.create(year=2025, load_number=12)

    def test_get_prefills_default_store_and_selected_load(self):
        response = self.client.get(
            reverse("add_extra_load_item"),
            {"load": self.load.id, "customer_code": "cust001"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["form"].initial["store"], self.store)
        self.assertEqual(response.context["form"].initial["load"], self.load.id)
        self.assertEqual(response.context["form"].initial["customer_code"], "cust001")
        self.assertContains(response, "Save Extra Load Item")
        self.assertContains(response, 'name="manufacturer"')

    def test_get_without_default_store_keeps_store_unset(self):
        self.user.userprofile.default_store = None
        self.user.userprofile.save(update_fields=["default_store"])

        response = self.client.get(reverse("add_extra_load_item"))

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("store", response.context["form"].initial)

    def test_post_creates_extra_load_item_and_redirects_to_review_load(self):
        response = self.client.post(
            reverse("add_extra_load_item"),
            data={
                "name": "Patio Chairs",
                "category": ExtraLoadItem.Category.FURNITURE,
                "checklist_type": ChecklistVariant.ORDERED_SHED,
                "serial": "ELI-100",
                "customer_code": "cust001",
                "width": "8",
                "length": "10",
                "store": self.store.id,
                "load": self.load.id,
                "notes": "Stack carefully",
            },
        )

        self.assertRedirects(response, reverse("review_load", args=[self.load.id]))
        item = ExtraLoadItem.objects.get()
        self.assertEqual(item.name, "Patio Chairs")
        self.assertEqual(item.customer_code, "CUST001")
        self.assertEqual(item.store, self.store)
        self.assertEqual(item.load, self.load)

    def test_post_without_load_redirects_to_loads_page(self):
        response = self.client.post(
            reverse("add_extra_load_item"),
            data={
                "name": "Loose Hardware",
                "category": ExtraLoadItem.Category.MISC,
                "checklist_type": ChecklistVariant.ORDERED_SHED,
                "serial": "",
                "width": "",
                "length": "",
                "store": self.store.id,
                "notes": "",
            },
        )

        self.assertRedirects(response, reverse("loads"))
        self.assertEqual(ExtraLoadItem.objects.filter(name="Loose Hardware").count(), 1)

    def test_loads_page_includes_add_extra_load_item_link(self):
        self.load.pickup_date = date(2025, 8, 1)
        self.load.save(update_fields=["pickup_date"])

        response = self.client.get(reverse("loads"))

        self.assertContains(response, reverse("add_extra_load_item"))

import pytest

from django.contrib import admin
from django.test import SimpleTestCase

from inventory.admin import ExtraLoadItemAdmin, ShedShipmentPartAdmin
from inventory.models import ExtraLoadItem, ShedShipmentPart

pytestmark = pytest.mark.fast


class OtherLoadsAdminTests(SimpleTestCase):
    def test_extra_load_item_admin_registered_with_expected_config(self):
        self.assertIn(ExtraLoadItem, admin.site._registry)
        model_admin = admin.site._registry[ExtraLoadItem]
        self.assertIsInstance(model_admin, ExtraLoadItemAdmin)
        self.assertIn("name", model_admin.list_display)
        self.assertIn("customer_code", model_admin.list_display)
        self.assertIn("customer_code", model_admin.search_fields)
        self.assertIn("on_deck", model_admin.list_display)
        self.assertIn("contained_in_sheds", model_admin.filter_horizontal)

    def test_shed_shipment_part_admin_registered_with_expected_config(self):
        self.assertIn(ShedShipmentPart, admin.site._registry)
        model_admin = admin.site._registry[ShedShipmentPart]
        self.assertIsInstance(model_admin, ShedShipmentPartAdmin)
        self.assertIn("serial", model_admin.list_display)
        self.assertIn("on_deck", model_admin.list_display)
        self.assertIn("contained_in_sheds", model_admin.filter_horizontal)

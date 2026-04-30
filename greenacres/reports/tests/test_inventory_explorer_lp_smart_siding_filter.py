from django.contrib.auth import get_user_model
from django.http import QueryDict
from django.test import TestCase
from django.urls import reverse
from inventory.models import Shed

from reports.querying.inventory_explorer import ExplorerParams, build_queryset, parse_params


class InventoryExplorerLPSmartSidingFilterTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.user = User.objects.create_user(
            username="lp-filter-user",
            password="testpass123",
            is_staff=True,
        )

        Shed.objects.create(
            serial="LP-YES",
            width="10",
            length="12",
            style="M",
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status=Shed.Status.INVENTORY,
            lp_smart_siding=True,
        )
        Shed.objects.create(
            serial="LP-NO",
            width="10",
            length="12",
            style="M",
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status=Shed.Status.INVENTORY,
            lp_smart_siding=False,
        )

    def setUp(self):
        self.client.force_login(self.user)

    def test_parse_params_reads_true_false_values(self):
        true_params = parse_params(QueryDict("scope=inventory&lp_smart_siding=true"))
        false_params = parse_params(QueryDict("scope=inventory&lp_smart_siding=false"))
        any_params = parse_params(QueryDict("scope=inventory"))

        self.assertIs(true_params.lp_smart_siding, True)
        self.assertIs(false_params.lp_smart_siding, False)
        self.assertIsNone(any_params.lp_smart_siding)

    def test_build_queryset_filters_for_lp_smart_siding_true(self):
        params = ExplorerParams(scope="inventory", lp_smart_siding=True)
        serials = set(build_queryset(params).values_list("serial", flat=True))
        self.assertEqual(serials, {"LP-YES"})

    def test_build_queryset_filters_for_lp_smart_siding_false(self):
        params = ExplorerParams(scope="inventory", lp_smart_siding=False)
        serials = set(build_queryset(params).values_list("serial", flat=True))
        self.assertEqual(serials, {"LP-NO"})

    def test_inventory_explorer_data_endpoint_includes_lp_smart_siding_field(self):
        """JSON endpoint includes lp_smart_siding so the client can filter on it."""
        url = reverse("inventory_explorer_data")

        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        data = resp.json()

        sheds_by_serial = {s["serial"]: s for s in data["sheds"]}
        self.assertIn("LP-YES", sheds_by_serial)
        self.assertIn("LP-NO", sheds_by_serial)
        self.assertTrue(sheds_by_serial["LP-YES"]["lp_smart_siding"])
        self.assertFalse(sheds_by_serial["LP-NO"]["lp_smart_siding"])

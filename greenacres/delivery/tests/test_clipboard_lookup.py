"""Clipboard Lookup: matching, dates, text to paste, and who can see what (#708)."""

from datetime import date, datetime
from datetime import timezone as dt_timezone
from unittest.mock import patch

import pytest
from delivery.services.clipboard_lookup import lookup
from django.contrib.auth.models import Group, User
from django.db import connection
from django.test import Client, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from inventory.models import (
    ExtraLoadItem,
    POLineItem,
    POShippingShedLink,
    ShadeStructure,
    Shed,
    ShedShipmentPart,
    TruckLoad,
)
from inventory.set_tag_models import SetTagItem
from stores.models import Store

pytestmark = pytest.mark.fast

TODAY = date(2027, 2, 1)
# A Wednesday. Loads picked up that week are estimated from Monday 2/15/2027.
PICKUP = date(2027, 2, 10)


class LookupCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("seller", password="pw")
        cls.store = Store.objects.create(name="Test Store", code="test-store")
        cls.load = TruckLoad.objects.create(
            year=2027, load_number=3, pickup_date=PICKUP
        )

    def setUp(self):
        today = patch("django.utils.timezone.localdate", return_value=TODAY)
        today.start()
        self.addCleanup(today.stop)

    def shed(self, serial="LS274001", **values):
        fields = {
            "customer_code": "BUYER01",
            "width": "10",
            "length": "12",
            "style": Shed.Style.CAPE_COD,
            "siding_color": Shed.Color.WHITE,
            "trim_color": Shed.Color.BLACK,
            "roofing_color": Shed.RoofingColor.DUAL_BLACK,
            "status": Shed.Status.ORDERED,
            "store": self.store,
            "load": self.load,
        }
        return Shed.objects.create(serial=serial, **{**fields, **values})

    def structure(self, serial="CL274001", **values):
        fields = {
            "customer_code": "BUYER01",
            "width": "14",
            "length": "20",
            "structure_style": ShadeStructure.StructureStyle.PAVILION,
            "shape": ShadeStructure.Shape.RECTANGLE,
        }
        return ShadeStructure.objects.create(serial=serial, **{**fields, **values})

    def extra(self, **values):
        fields = {"name": "Patio set", "po_number": "0012345", "load": self.load}
        return ExtraLoadItem.objects.create(**{**fields, **values})

    def find(self, text, choice="", user=None):
        return lookup(user or self.user, text, choice)

    def outputs(self, text):
        match = self.find(text).match
        return {output.slug: output.text for output in match.outputs}


class MatchingTests(LookupCase):
    def test_shed_serial_ignores_case_and_outer_space(self):
        shed = self.shed()
        result = self.find("  ls274001\n")
        self.assertEqual(result.state, "matched")
        self.assertEqual(result.match.key, f"shed:{shed.pk}")
        self.assertEqual(result.match.customer, "BUYER01")
        self.assertEqual(result.match.matched_on, ["Serial"])

    def test_shade_structure_serial(self):
        structure = self.structure()
        self.assertEqual(self.find("CL274001").match.key, f"structure:{structure.pk}")

    def test_customer_with_one_record_and_with_several(self):
        shed = self.shed()
        self.assertEqual(self.find("buyer01").match.key, f"shed:{shed.pk}")
        structure = self.structure()
        extra = self.extra(customer_code="BUYER01")
        result = self.find("buyer01")
        self.assertEqual((result.state, result.total), ("ambiguous", 3))
        self.assertIsNone(result.match)
        self.assertEqual(
            {match.key for match in result.candidates},
            {f"shed:{shed.pk}", f"structure:{structure.pk}", f"extra:{extra.pk}"},
        )

    def test_choosing_a_candidate(self):
        shed = self.shed()
        self.shed("LS274002")
        result = self.find("BUYER01", f"shed:{shed.pk}")
        self.assertEqual((result.state, result.chosen), ("matched", True))
        self.assertEqual(result.match.title, "LS274001")

    def test_choice_must_be_one_of_the_matches(self):
        self.shed()
        self.shed("LS274002")
        other = self.shed("LS274003", customer_code="OTHER")
        result = self.find("BUYER01", f"shed:{other.pk}")
        self.assertEqual(result.state, "ambiguous")

    def test_po_keeps_leading_zeros_and_punctuation(self):
        item = self.extra()
        self.assertEqual(self.find("0012345").match.key, f"extra:{item.pk}")
        for text in ("12345", "00-12345", "0012345-1", "001234"):
            self.assertEqual(self.find(text).state, "none", text)

    def test_several_items_on_one_po(self):
        self.extra()
        self.extra(name="Umbrella")
        self.assertEqual(self.find("0012345").total, 2)

    def test_po_linked_to_a_shed_from_the_shipping_pdf(self):
        shed = self.shed()
        POShippingShedLink.objects.create(
            shed=shed, po_number="PO-77", normalized_po_number="PO77"
        )
        match = self.find("po-77").match
        self.assertEqual(match.key, f"shed:{shed.pk}")
        self.assertIn(("po", "PO number", "PO-77"), match.identifiers)

    def test_a_record_matching_twice_is_listed_once(self):
        shed = self.shed()
        POShippingShedLink.objects.create(
            shed=shed, po_number=shed.serial, normalized_po_number=shed.serial
        )
        result = self.find(shed.serial)
        self.assertEqual(result.state, "matched")
        self.assertEqual(result.match.matched_on, ["Serial", "PO number"])

    def test_set_tag_invoice_finds_its_po_and_load(self):
        self.extra(store=self.store)
        item = SetTagItem.objects.create(
            description="Coastal set",
            ebms_invoice_number="INV-9",
            ebms_po_number="0012345",
            item_number="SET-1",
        )
        for text in ("inv-9", "SET-1"):
            match = self.find(text).match
            self.assertEqual(match.key, f"set-tag:{item.pk}")
            self.assertEqual(
                match.outputs[0].text, "Load 2027-3, Est. Arrival 2/15 (Test Store)"
            )
        self.assertEqual(self.find("0012345").state, "ambiguous")

    def test_load_labels(self):
        for text in ("2027-3", "2027 Load #3", "Load 2027-3", "truck load 3"):
            self.assertEqual(self.find(text).match.key, f"load:{self.load.pk}", text)
        # A bare number could be anything, so it is not taken for a load.
        self.assertEqual(self.find("3").state, "none")
        self.assertEqual(self.find("load 99999999999999999999").state, "none")

    def test_load_without_a_year_lists_every_year(self):
        TruckLoad.objects.create(year=2026, load_number=3)
        self.assertEqual(self.find("Load 3").state, "ambiguous")
        self.assertEqual(self.find("2027-3").state, "matched")

    def test_a_load_label_that_is_also_a_po_is_not_guessed(self):
        self.extra(po_number="2027-3")
        self.assertEqual(self.find("2027-3").state, "ambiguous")

    def test_load_lists_what_it_carries_including_contained_cargo(self):
        host = self.shed()
        self.shed("LS274002", load=None, contained_in_shed=host)
        self.structure(contained_in_shed=host)
        self.extra(customer_code="CHAIRS")
        self.extra(name="Never coming", po_number="X-1", cancelled=True)
        self.shed("LS274009", load=None)
        split = self.shed("LS274010", load=None)
        for name in ("Left", "Right"):
            ShedShipmentPart.objects.create(
                shed=split, part_name=name, width="10", length="12", load=self.load
            )
        items = self.find("2027-3").match.items
        self.assertEqual(
            [item["label"] for item in items],
            [
                "LS274001",
                "LS274002",
                "LS274010",
                "CL274001",
                "Patio set · 0012345",
            ],
        )

    def test_load_lists_a_split_shed_whose_part_rides_inside_another(self):
        host = self.shed()
        split = self.shed("LS274010", load=None)
        part = ShedShipmentPart.objects.create(
            shed=split, part_name="Left", width="10", length="12"
        )
        part.contained_in_sheds.add(host)
        match = self.find("LS274010").match
        self.assertEqual(match.shipments[0].load, self.load)
        items = self.find("2027-3").match.items
        self.assertEqual([item["label"] for item in items], ["LS274001", "LS274010"])

    def test_wildcards_are_plain_text(self):
        self.shed()
        for text in ("LS27400_", "LS%", "LS274"):
            self.assertEqual(self.find(text).state, "none", text)

    def test_empty_and_non_identifier_text(self):
        for text, state in (
            ("", "empty"),
            (" \n ", "empty"),
            ("LS274001\nLS274002", "invalid"),
            ("LS274001\tBUYER01", "invalid"),
            ("---", "invalid"),
            ("x" * 81, "invalid"),
            ("LS27\x004001", "invalid"),
        ):
            self.assertEqual(self.find(text).state, state, repr(text))

    def test_long_lists_are_cut_and_put_open_work_first(self):
        for number in range(3):
            self.shed(f"LS27400{number}", customer_code="GAGA")
        Shed.objects.filter(serial="LS274002").update(status=Shed.Status.SOLD)
        with patch("delivery.services.clipboard_lookup.MAX_CANDIDATES", 2):
            result = self.find("GAGA")
        self.assertEqual((result.total, result.hidden_count), (3, 1))
        self.assertEqual(
            [match.title for match in result.candidates], ["LS274001", "LS274000"]
        )


class DateTests(LookupCase):
    def memo(self, text="LS274001"):
        return self.outputs(text)["po-memo"]

    def test_estimate_is_the_dashboards_own(self):
        from delivery.views import _dashboard_delivery_dates

        # Two loads in one pickup week: the dashboard puts the second a day later.
        second = TruckLoad.objects.create(year=2027, load_number=4, pickup_date=PICKUP)
        self.shed(load=second)
        self.assertEqual(_dashboard_delivery_dates()[second.pk], date(2027, 2, 16))
        self.assertEqual(self.memo(), "Load 2027-4, Est. Arrival 2/16 (Test Store)")

    def test_year_is_shown_when_it_is_not_the_loads_year(self):
        load = TruckLoad.objects.create(
            year=2026, load_number=60, pickup_date=date(2026, 12, 30)
        )
        self.shed(load=load)
        self.assertEqual(
            self.memo(), "Load 2026-60, Est. Arrival 1/4/2027 (Test Store)"
        )

    def test_received_date_is_never_called_an_estimate(self):
        TruckLoad.objects.filter(pk=self.load.pk).update(
            received_date=date(2027, 2, 17)
        )
        self.shed(status=Shed.Status.INVENTORY)
        outputs = self.outputs("LS274001")
        self.assertEqual(outputs["po-memo"], "Load 2027-3, Received 2/17 (Test Store)")
        self.assertIn("Arrived at Test Store on 2/17/2027.", outputs["arrival-note"])
        self.assertNotIn("stimated", "".join(outputs.values()))

    def test_no_pickup_date(self):
        load = TruckLoad.objects.create(year=2027, load_number=8)
        self.shed(load=load)
        self.assertEqual(self.memo(), "Load 2027-8, Arrival Date Unknown (Test Store)")

    def test_no_load_keeps_a_pickup_date_apart_from_arrival(self):
        self.shed(load=None, pickup_date=PICKUP)
        outputs = self.outputs("LS274001")
        self.assertEqual(
            outputs["po-memo"],
            "No Load Assigned, Arrival Date Unknown (Test Store)",
        )
        self.assertIn("Scheduled pickup: 2/10/2027", outputs["task-note"])

    def test_vendor_po_date_is_not_an_arrival_date(self):
        item = self.extra(load=None)
        POLineItem.objects.create(
            extra_load_item=item, sku="A", quantity=1, eta_date=date(2027, 3, 1)
        )
        match = self.find("0012345").match
        self.assertIn(("PO line ETA", "3/1/2027"), match.notes)
        self.assertNotIn("3/1", "".join(output.text for output in match.outputs))

    def test_unreceived_load_older_than_the_dashboard_window(self):
        load = TruckLoad.objects.create(
            year=2020, load_number=1, pickup_date=date(2020, 1, 1)
        )
        self.shed(load=load)
        self.assertEqual(self.memo(), "Load 2020-1, Arrival Date Unknown (Test Store)")

    def test_past_estimate_says_so(self):
        self.shed()
        with patch("django.utils.timezone.localdate", return_value=date(2027, 3, 1)):
            match = self.find("LS274001").match
            note = {o.slug: o.text for o in match.outputs}["arrival-note"]
            self.assertIn("not marked received", match.shipments[0].arrival.text)
        self.assertIn("Was estimated to arrive", note)

    def test_shed_in_stock_on_an_open_load(self):
        self.shed(status=Shed.Status.INVENTORY)
        self.assertEqual(
            self.memo(), "Load 2027-3, Received (date not recorded) (Test Store)"
        )

    def test_pending_item_on_a_received_load(self):
        TruckLoad.objects.filter(pk=self.load.pk).update(
            received_date=date(2027, 2, 17)
        )
        self.extra()
        self.assertEqual(
            self.memo("0012345"),
            "Load 2027-3, Truck Received 2/17, Item Not Marked Received",
        )

    def test_received_and_cancelled_extra_items(self):
        self.extra(
            received_at=datetime(2027, 2, 19, 15, tzinfo=dt_timezone.utc),
        )
        self.assertEqual(self.memo("0012345"), "Load 2027-3, Received 2/19")
        self.extra(po_number="GONE-1", cancelled=True)
        outputs = self.outputs("GONE-1")
        self.assertEqual(outputs["po-memo"], "Load 2027-3, Cancelled")
        self.assertNotIn("stimated", outputs["arrival-note"])

    def test_contained_cargo_uses_the_host_sheds_load(self):
        host = self.shed("LS274050")
        self.shed(load=None, contained_in_shed=host)
        self.structure(contained_in_shed=host, store=self.store)
        for serial in ("LS274001", "CL274001"):
            self.assertEqual(
                self.memo(serial), "Load 2027-3, Est. Arrival 2/15 (Test Store)"
            )
            self.assertIn(("Ships inside", "LS274050"), self.find(serial).match.notes)

    def test_split_shed_names_each_part(self):
        shed = self.shed(load=None)
        other = TruckLoad.objects.create(year=2027, load_number=9)
        for name, load in (("Left", self.load), ("Right", other)):
            ShedShipmentPart.objects.create(
                shed=shed, part_name=name, width="10", length="12", load=load
            )
        self.assertEqual(
            self.memo(),
            "Left: Load 2027-3, Est. Arrival 2/15; "
            "Right: Load 2027-9, Arrival Date Unknown (Test Store)",
        )
        self.assertEqual(self.outputs("LS274001")["load-2"], "2027-9")


class OutputTests(LookupCase):
    def test_every_format_for_a_shed(self):
        self.shed()
        self.assertEqual(
            self.outputs("LS274001"),
            {
                "po-memo": "Load 2027-3, Est. Arrival 2/15 (Test Store)",
                "arrival-note": (
                    "Shed LS274001: Estimated to arrive at Test Store on 2/15/2027. "
                    "This is not a delivery appointment."
                ),
                "task-note": (
                    "Delivery / site prep: Shed LS274001 (10x12 Cape Cod)\n"
                    "Customer: BUYER01\n"
                    "Load 2027-3, Est. Arrival 2/15 (Test Store)\n"
                    "Scheduled pickup: 2/10/2027\n"
                    "Customer delivery appointment: confirm separately"
                ),
                "serial": "LS274001",
                "customer": "BUYER01",
                "load": "2027-3",
            },
        )

    def test_load_has_no_customer_note(self):
        """A load carries several customers' items, so nothing on it is for one of them."""
        self.shed()
        outputs = self.outputs("2027-3")
        self.assertNotIn("arrival-note", outputs)
        self.assertIn("- Shed · LS274001 · Customer BUYER01", outputs["task-note"])


class AccessTests(LookupCase):
    def setUp(self):
        super().setUp()
        self.url = reverse("clipboard_lookup")

    def post(self, text, **values):
        return self.client.post(self.url, {"clipboard_text": text, **values})

    def test_requires_login(self):
        self.shed()
        response = self.post("LS274001")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login", response["Location"])

    def test_post_only_with_csrf(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(self.url).status_code, 405)
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.user)
        response = strict.post(self.url, {"clipboard_text": "LS274001"})
        self.assertEqual(response.status_code, 403)

    def test_response_states_and_headers(self):
        self.shed()
        self.shed("LS274002")
        self.client.force_login(self.user)
        for text, state in (
            ("LS274001", "matched"),
            ("BUYER01", "ambiguous"),
            ("NOPE", "none"),
            ("", "empty"),
            ("a\nb", "invalid"),
        ):
            response = self.post(text)
            self.assertContains(response, f'data-clipboard-result="{state}"')
            self.assertIn("no-store", response["Cache-Control"])

    def test_copied_text_is_escaped(self):
        self.client.force_login(self.user)
        response = self.post("<script>x</script>")
        self.assertNotContains(response, "<script>")
        self.assertContains(response, "&lt;script&gt;")

    def test_lookup_writes_nothing(self):
        shed = self.shed()
        self.extra(customer_code="BUYER01")
        self.client.force_login(self.user)
        for text, match in (
            ("BUYER01", ""),
            ("BUYER01", f"shed:{shed.pk}"),
            ("2027-3", ""),
        ):
            with CaptureQueriesContext(connection) as queries:
                self.assertEqual(self.post(text, match=match).status_code, 200)
            self.assertEqual(
                [q["sql"] for q in queries if not q["sql"].startswith("SELECT")], []
            )

    def test_store_limited_user(self):
        group = Group.objects.create(name="Store: Other Store")
        other = Store.objects.create(name="Other Store", code="other-store")
        limited = User.objects.create_user("limited")
        limited.groups.add(group)
        hidden = self.shed()
        self.assertEqual(self.find("LS274001", user=limited).state, "none")
        self.assertEqual(self.find("2027-3", user=limited).state, "none")
        self.assertEqual(
            self.find("BUYER01", f"shed:{hidden.pk}", user=limited).state, "none"
        )
        self.shed("LS274002", store=other)
        match = self.find("2027-3", user=limited).match
        self.assertEqual([item["label"] for item in match.items], ["LS274002"])
        self.assertEqual(self.find("LS274001").state, "matched")

    def test_navbar_button_is_for_signed_in_users(self):
        self.client.force_login(self.user)
        self.assertContains(self.client.get(reverse("home")), "clipboard-lookup-open")
        self.client.logout()
        self.assertNotContains(
            self.client.get(reverse("login")), "clipboard-lookup-open"
        )

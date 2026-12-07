"""Tests for the offline viewer snapshot (issue #491, phase 1)."""

from datetime import date, timedelta
from itertools import count

from django.contrib.auth.models import Group, User
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from accounts.models import UserProfile
from inventory.models import (ExtraLoadItem, ShadeStructure, Shed, ShedOption,
                              ShedOptionAssignment, ShedShipmentPart,
                              TruckLoad)
from stores.models import Store

URL = "/api/offline/snapshot/"
_serials = count(1)


def make_shed(**overrides):
    n = next(_serials)
    fields = dict(
        serial=f"LS{n:05d}",
        customer_code=f"C{n:04d}",
        width="12",
        length="20",
        style="M",
        status=Shed.Status.INVENTORY,
        siding_painted=True,
        siding_color="Whi",
        trim_color="Brown",
        roofing_color="DBla",
    )
    fields.update(overrides)
    return Shed.objects.create(**fields)


def make_load(number, *, picked_up=True, received=False, year=2026):
    return TruckLoad.objects.create(
        year=year,
        load_number=number,
        pickup_date=date.today() + timedelta(days=number) if picked_up else None,
        received_date=(
            date.today() + timedelta(days=number) if received and picked_up else None
        ),
    )


def make_shade(load, **overrides):
    n = next(_serials)
    fields = dict(
        serial=f"CL{n:05d}",
        customer_code=f"S{n:04d}",
        width="12",
        length="12",
        structure_style="PAV",
        shape="OCT",
        load=load,
    )
    fields.update(overrides)
    return ShadeStructure.objects.create(**fields)


def make_extra(load, **overrides):
    n = next(_serials)
    fields = dict(name=f"Chair set {n}", serial=f"EX{n:05d}", load=load)
    fields.update(overrides)
    return ExtraLoadItem.objects.create(**fields)


class SnapshotBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        # Stores may already exist from data migrations.
        cls.marietta, _ = Store.objects.get_or_create(
            code="marietta", defaults={"name": "Marietta"}
        )
        cls.elk, _ = Store.objects.get_or_create(code="elk", defaults={"name": "Elk"})

    def user_for(self, store=None, *, management=False, superuser=False, name=None):
        user = User.objects.create_user(
            username=name or f"u{next(_serials)}",
            password="pw",
            is_superuser=superuser,
        )
        if store is not None:
            UserProfile.objects.create(user=user, default_store=store)
        if management:
            user.groups.add(Group.objects.get_or_create(name="Management")[0])
        return user

    def snapshot(self, user):
        client = APIClient()
        client.force_authenticate(user)
        response = client.get(URL)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()


class ContractTests(SnapshotBase):
    def test_requires_authentication(self):
        self.assertIn(APIClient().get(URL).status_code, (401, 403))

    def test_is_get_only(self):
        client = APIClient()
        client.force_authenticate(self.user_for(self.marietta))
        for method in ("post", "put", "patch", "delete"):
            self.assertEqual(getattr(client, method)(URL).status_code, 405, method)

    def test_envelope_is_versioned_and_not_cacheable(self):
        client = APIClient()
        client.force_authenticate(self.user_for(self.marietta))
        response = client.get(URL)
        data = response.json()
        self.assertEqual(response["Cache-Control"], "no-store")
        for key in (
            "schema_version",
            "min_viewer_version",
            "generated_at",
            "scope",
            "loads",
            "inventory",
        ):
            self.assertIn(key, data)
        self.assertGreaterEqual(data["schema_version"], data["min_viewer_version"])

    def test_scope_identifies_user_and_store(self):
        user = self.user_for(self.marietta)
        scope = self.snapshot(user)["scope"]
        self.assertEqual(scope["user_id"], user.pk)
        self.assertEqual(scope["store_id"], self.marietta.pk)
        self.assertEqual(scope["store_name"], "Marietta")
        self.assertFalse(scope["all_stores"])
        self.assertIsNone(scope["reason"])


class ContentTests(SnapshotBase):
    def setUp(self):
        self.user = self.user_for(self.marietta)

    def test_only_scheduled_unreceived_loads(self):
        scheduled = make_load(1)
        received = make_load(2, received=True)
        unscheduled = make_load(3, picked_up=False)
        for load in (scheduled, received, unscheduled):
            make_shed(load=load, status=Shed.Status.ORDERED, store=self.marietta)

        ids = [load["id"] for load in self.snapshot(self.user)["loads"]]
        self.assertEqual(ids, [scheduled.pk])

    def test_load_carries_sheds_parts_extras_and_shade(self):
        load = make_load(1)
        shed = make_shed(
            load=load,
            status=Shed.Status.ORDERED,
            store=self.marietta,
            customer_code="ABC123",
        )
        part = ShedShipmentPart.objects.create(
            shed=shed, part_name="B", width="8", length="10", load=load
        )
        extra = make_extra(load, store=self.marietta)
        shade = make_shade(load, store=self.marietta)

        data = self.snapshot(self.user)["loads"][0]

        self.assertEqual(data["label"], "2026 Load #1")
        self.assertEqual([s["id"] for s in data["sheds"]], [shed.pk])
        self.assertEqual([p["id"] for p in data["shipment_parts"]], [part.pk])
        self.assertEqual([e["id"] for e in data["extra_items"]], [extra.pk])
        self.assertEqual([s["id"] for s in data["shade_structures"]], [shade.pk])
        self.assertEqual(data["shipment_parts"][0]["serial"], f"{shed.serial}-B")
        self.assertEqual(data["shipment_parts"][0]["customer_code"], "ABC123")

    def test_labels_are_resolved_for_the_phone(self):
        load = make_load(1)
        make_shed(load=load, store=self.marietta, status=Shed.Status.ORDERED)
        shed = self.snapshot(self.user)["loads"][0]["sheds"][0]
        self.assertEqual(shed["style"], "Monterey")
        self.assertEqual(shed["siding_color"], "White")
        self.assertEqual(shed["siding"], "Painted")

    def test_inventory_is_only_status_inventory(self):
        keep = make_shed(store=self.marietta)
        for status in (
            Shed.Status.WISH_LIST,
            Shed.Status.TO_ORDER,
            Shed.Status.ORDERED,
            Shed.Status.SOLD,
        ):
            make_shed(status=status, store=self.marietta)

        ids = [s["id"] for s in self.snapshot(self.user)["inventory"]]
        self.assertEqual(ids, [keep.pk])

    def test_containment_and_on_deck(self):
        load = make_load(1)
        host = make_shed(
            load=load, store=self.marietta, status=Shed.Status.ORDERED, serial="HOST1"
        )
        inside = make_extra(load, store=self.marietta)
        inside.contained_in_sheds.add(host)
        loose = make_extra(load, store=self.marietta)

        extras = {
            e["id"]: e for e in self.snapshot(self.user)["loads"][0]["extra_items"]
        }
        self.assertEqual(extras[inside.pk]["contained_in_serials"], ["HOST1"])
        self.assertFalse(extras[inside.pk]["on_deck"])
        self.assertTrue(extras[loose.pk]["on_deck"])

    def test_kit_is_derived_from_options(self):
        shed = make_shed(store=self.marietta)
        option = ShedOption.objects.create(name="Kit")
        ShedOptionAssignment.objects.create(shed=shed, option=option)
        plain = make_shed(store=self.marietta)

        by_id = {s["id"]: s for s in self.snapshot(self.user)["inventory"]}
        self.assertTrue(by_id[shed.pk]["is_kit"])
        self.assertFalse(by_id[plain.pk]["is_kit"])
        self.assertEqual(by_id[shed.pk]["options"][0]["name"], "Kit")

    def test_free_text_notes_are_not_sent_for_sheds(self):
        make_shed(store=self.marietta, notes="Call Mrs. Smith 555-0100")
        payload = self.snapshot(self.user)
        self.assertNotIn("notes", payload["inventory"][0])
        self.assertNotIn("Smith", str(payload))


class ScopeTests(SnapshotBase):
    def test_store_user_sees_own_and_unassigned_but_not_other_stores(self):
        mine = make_shed(store=self.marietta)
        unassigned = make_shed(store=None)
        make_shed(store=self.elk)

        ids = {
            s["id"] for s in self.snapshot(self.user_for(self.marietta))["inventory"]
        }
        self.assertEqual(ids, {mine.pk, unassigned.pk})

    def test_load_with_only_other_store_items_is_hidden(self):
        elk_load = make_load(1)
        make_shed(load=elk_load, store=self.elk, status=Shed.Status.ORDERED)
        mine_load = make_load(2)
        make_shed(load=mine_load, store=self.marietta, status=Shed.Status.ORDERED)

        ids = [
            load["id"] for load in self.snapshot(self.user_for(self.marietta))["loads"]
        ]
        self.assertEqual(ids, [mine_load.pk])

    def test_mixed_load_lists_only_in_scope_items(self):
        load = make_load(1)
        mine = make_shed(load=load, store=self.marietta, status=Shed.Status.ORDERED)
        make_shed(load=load, store=self.elk, status=Shed.Status.ORDERED)
        make_extra(load, store=self.elk)
        make_shade(load, store=self.elk)

        data = self.snapshot(self.user_for(self.marietta))["loads"][0]
        self.assertEqual([s["id"] for s in data["sheds"]], [mine.pk])
        self.assertEqual(data["extra_items"], [])
        self.assertEqual(data["shade_structures"], [])

    def test_shipment_parts_follow_their_sheds_store(self):
        load = make_load(1)
        elk_shed = make_shed(store=self.elk, status=Shed.Status.ORDERED)
        ShedShipmentPart.objects.create(
            shed=elk_shed, part_name="A", width="8", length="8", load=load
        )
        mine_shed = make_shed(store=self.marietta, status=Shed.Status.ORDERED)
        mine_part = ShedShipmentPart.objects.create(
            shed=mine_shed, part_name="A", width="8", length="8", load=load
        )

        data = self.snapshot(self.user_for(self.marietta))["loads"][0]
        self.assertEqual([p["id"] for p in data["shipment_parts"]], [mine_part.pk])

    def test_user_without_store_defaults_to_marietta(self):
        mine = make_shed(store=self.marietta)
        make_shed(store=self.elk)
        data = self.snapshot(self.user_for(None))
        self.assertEqual([s["id"] for s in data["inventory"]], [mine.pk])
        self.assertEqual(data["scope"]["store_id"], self.marietta.pk)
        self.assertFalse(data["scope"]["all_stores"])
        self.assertIsNone(data["scope"]["reason"])

    def test_user_without_store_is_empty_if_marietta_is_missing(self):
        from api.offline_snapshot import resolve_scope

        Store.objects.filter(pk=self.marietta.pk).delete()
        data = self.snapshot(self.user_for(None))
        self.assertEqual(data["inventory"], [])
        self.assertEqual(data["scope"]["reason"], "no_store_assigned")
        self.assertTrue(resolve_scope(self.user_for(None)).is_empty)

    def test_management_without_a_store_gets_everything(self):
        a = make_shed(store=self.marietta)
        b = make_shed(store=self.elk)
        empty_load = make_load(1)

        data = self.snapshot(self.user_for(None, management=True))
        self.assertTrue(data["scope"]["all_stores"])
        self.assertEqual({s["id"] for s in data["inventory"]}, {a.pk, b.pk})
        self.assertEqual([load["id"] for load in data["loads"]], [empty_load.pk])

    def test_superuser_without_a_store_gets_everything(self):
        make_shed(store=self.elk)
        data = self.snapshot(self.user_for(None, superuser=True))
        self.assertTrue(data["scope"]["all_stores"])
        self.assertEqual(len(data["inventory"]), 1)

    def test_management_with_a_store_stays_scoped_to_it(self):
        mine = make_shed(store=self.marietta)
        make_shed(store=self.elk)

        data = self.snapshot(self.user_for(self.marietta, management=True))
        self.assertFalse(data["scope"]["all_stores"])
        self.assertEqual([s["id"] for s in data["inventory"]], [mine.pk])

    def test_scoped_user_does_not_see_empty_loads(self):
        make_load(1)
        self.assertEqual(self.snapshot(self.user_for(self.marietta))["loads"], [])


class QueryCountTests(SnapshotBase):
    def _count_queries(self, user):
        client = APIClient()
        client.force_authenticate(user)
        with CaptureQueriesContext(connection) as ctx:
            self.assertEqual(client.get(URL).status_code, 200)
        return len(ctx)

    def _populate(self, loads):
        for _ in range(loads):
            load = make_load(1000 + next(_serials))
            for _ in range(3):
                shed = make_shed(
                    load=load, store=self.marietta, status=Shed.Status.ORDERED
                )
                option = ShedOption.objects.create(name=f"Option {next(_serials)}")
                ShedOptionAssignment.objects.create(shed=shed, option=option)
                ShedShipmentPart.objects.create(
                    shed=shed, part_name="B", width="8", length="8", load=load
                ).contained_in_sheds.add(shed)
            make_shade(load, store=self.marietta)
            extra = make_extra(load, store=self.marietta)
            extra.contained_in_sheds.add(shed)
            make_shed(store=self.marietta)

    def test_query_count_does_not_grow_with_data(self):
        user = self.user_for(self.marietta)
        self._populate(1)
        small = self._count_queries(user)
        self._populate(8)
        large = self._count_queries(user)

        self.assertEqual(small, large)
        self.assertLessEqual(large, 32)


class V2SectionTests(SnapshotBase):
    def test_schema_version_is_2_and_older_viewers_still_work(self):
        data = self.snapshot(self.user_for(self.marietta))
        self.assertEqual(data["schema_version"], 2)
        self.assertEqual(data["min_viewer_version"], 1)
        for key in ("wishlist", "shade_structures", "extra_items", "reference"):
            self.assertIn(key, data)

    def test_wishlist_includes_wish_to_order_and_ordered_in_scope(self):
        wl = make_shed(store=self.marietta, status=Shed.Status.WISH_LIST)
        to = make_shed(store=self.marietta, status=Shed.Status.TO_ORDER)
        od = make_shed(store=self.marietta, status=Shed.Status.ORDERED)
        make_shed(store=self.marietta, status=Shed.Status.INVENTORY)
        make_shed(store=self.elk, status=Shed.Status.WISH_LIST)

        data = self.snapshot(self.user_for(self.marietta))
        self.assertEqual({s["id"] for s in data["wishlist"]}, {wl.pk, to.pk, od.pk})

    def test_shade_structures_are_scoped_and_not_only_on_loads(self):
        mine = make_shade(None, store=self.marietta)
        make_shade(None, store=self.elk)
        data = self.snapshot(self.user_for(self.marietta))
        self.assertEqual([s["id"] for s in data["shade_structures"]], [mine.pk])

    def test_extra_items_carry_load_dates_and_skip_unassigned(self):
        load = make_load(5, received=True)
        item = make_extra(load, store=self.marietta)
        make_extra(None, store=self.marietta)
        data = self.snapshot(self.user_for(self.marietta))
        self.assertEqual([i["id"] for i in data["extra_items"]], [item.pk])
        row = data["extra_items"][0]
        self.assertEqual(row["load_label"], f"{load.year} Load #5")
        self.assertEqual(row["delivery_date"], load.received_date.isoformat())

    def test_loads_have_state_and_received_loads_stay_while_in_inventory(self):
        upcoming = make_load(1)
        received_with_stock = make_load(2, received=True)
        make_shed(load=received_with_stock, store=self.marietta)
        received_empty = make_load(3, received=True)
        make_shed(load=received_empty, store=self.marietta, status=Shed.Status.SOLD)
        make_shed(load=upcoming, store=self.marietta, status=Shed.Status.ORDERED)

        data = self.snapshot(self.user_for(self.marietta))
        states = {load["id"]: load["state"] for load in data["loads"]}
        self.assertEqual(
            states,
            {upcoming.pk: "upcoming", received_with_stock.pk: "received"},
        )


class ReferenceTests(SnapshotBase):
    def setUp(self):
        from leadtime.models import LeadTime, Manufacturer
        from pos.models import (DeliveryPriceGroup, SitePrepType,
                                ZipDeliveryRate, ZipSitePrepSurcharge)
        from reference.models import VendorLink

        self.maker = Manufacturer.objects.create(
            name="Acme", code="ACM", category="sheds", shipping_days=3
        )
        self.dead = Manufacturer.objects.create(
            name="Gone", code="GON", category="sheds", active=False
        )
        LeadTime.objects.create(
            manufacturer=self.maker,
            product_line="Barn",
            leadtime_units="wks",
            lead_time="4-6",
        )
        VendorLink.objects.create(name="Public", url="https://example.com/a")
        VendorLink.objects.create(
            name="Secret", url="https://example.com/b", management_only=True
        )
        VendorLink.objects.create(
            name="Retired", url="https://example.com/c", manufacturer=self.dead
        )
        group = DeliveryPriceGroup.objects.create(
            name="G1", wide_6_8="125.50", bos=None
        )
        rate = ZipDeliveryRate.objects.create(
            zip_code="30060", delivery_price_group=group
        )
        self.prep = SitePrepType.objects.create(
            code="GRV", name="Gravel", base_price="100.00", price_per_square_foot="1.25"
        )
        ZipSitePrepSurcharge.objects.create(
            zip_delivery_rate=rate, site_prep_type=self.prep, surcharge="15.00"
        )
        self.group = group

    def test_lead_times_only_active_manufacturers(self):
        ref = self.snapshot(self.user_for(self.marietta))["reference"]
        names = [m["name"] for m in ref["lead_times"]["manufacturers"]]
        self.assertIn("Acme", names)
        self.assertNotIn("Gone", names)
        acme = next(
            m for m in ref["lead_times"]["manufacturers"] if m["name"] == "Acme"
        )
        lt = acme["lead_times"][0]
        self.assertEqual((lt["value"], lt["units"]), ("4-6", "wks"))

    def test_management_only_vendor_links_are_gated(self):
        staff = self.snapshot(self.user_for(self.marietta))["reference"]
        boss = self.snapshot(self.user_for(self.marietta, management=True))["reference"]
        staff_names = {v["name"] for v in staff["vendor_links"]}
        boss_names = {v["name"] for v in boss["vendor_links"]}
        self.assertIn("Public", staff_names)
        self.assertNotIn("Secret", staff_names)
        self.assertNotIn("Retired", staff_names)
        self.assertIn("Secret", boss_names)

    def test_delivery_prices_are_exact_cents_and_null_means_not_available(self):
        d = self.snapshot(self.user_for(self.marietta))["reference"]["delivery"]
        prices = d["groups"][str(self.group.pk)]["prices_cents"]
        self.assertEqual(prices["wide_6_8"], 12550)
        self.assertIsNone(prices["bos"])
        self.assertEqual(d["zips"]["30060"]["group"], self.group.pk)

    def test_site_prep_matches_the_online_calculation(self):
        from decimal import Decimal

        from pos.site_prep_pricing import calculate_site_prep_price

        d = self.snapshot(self.user_for(self.marietta))["reference"]["delivery"]
        sp = d["site_prep"]
        local = sp["local_price_cents"][str(self.prep.pk)]
        self.assertEqual(len(local), len(sp["widths"]) * len(sp["lengths"]))
        for key, cents in local.items():
            width, length = key.split("x")
            expected = calculate_site_prep_price(self.prep, width, length)[
                "local_price"
            ]
            self.assertEqual(Decimal(cents) / 100, expected)
        surcharge = d["zips"]["30060"]["surcharges_cents"][str(self.prep.pk)]
        self.assertEqual(surcharge, 1500)

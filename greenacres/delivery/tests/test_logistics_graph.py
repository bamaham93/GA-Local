from datetime import date, timedelta
from pathlib import Path

from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse
from django.contrib.contenttypes.models import ContentType
from inventory.models import (
    ChecklistItemState,
    ChecklistTemplate,
    ChecklistTemplateItem,
    ExtraLoadItem,
    POLineItem,
    Shed,
    ShedShipmentPart,
    ShadeStructure,
    TruckLoad,
)
from lot.models import LotMoveTask, LotZone
from leadtime.models import LeadTime, Manufacturer
from stores.models import Store


class LogisticsGraphAuthTests(TestCase):
    def test_dashboard_requires_login(self):
        response = self.client.get(reverse("logistics_graph_dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login", response["Location"])

    def test_data_requires_login(self):
        response = self.client.get(reverse("logistics_graph_data"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login", response["Location"])

    def test_advance_lane_requires_login(self):
        response = self.client.post(
            reverse("advance_load_logistics_lane", args=[1]),
            {"lane_id": 1},
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login", response["Location"])


class LogisticsGraphTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="planner", password="pw")
        self.client.force_login(self.user)

    def _load(self, num=1, pickup=None, received=None):
        return TruckLoad.objects.create(
            year=2026,
            load_number=num,
            pickup_date=pickup,
            received_date=received,
        )

    def _store(self, name="Logistics Test Marietta"):
        return Store.objects.create(
            name=name,
            code=f"logistics-{name.lower().replace(' ', '-')}",
        )

    def _shed(self, serial, **overrides):
        defaults = {
            "width": "10",
            "length": "12",
            "style": "M",
            "siding_painted": True,
            "siding_color": "Black",
            "trim_color": "Black",
            "roofing_color": "DBla",
            "status": Shed.Status.ORDERED,
        }
        defaults.update(overrides)
        return Shed.objects.create(serial=serial, **defaults)

    def _node_ids(self, payload):
        return {node["id"] for node in payload["nodes"]}

    def _edge_types(self, payload):
        return {edge["type"] for edge in payload["edges"]}

    def test_dashboard_renders_with_graph_endpoint(self):
        response = self.client.get(reverse("logistics_graph_dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="logistics-graph"')
        self.assertContains(response, reverse("logistics_graph_data"))
        self.assertContains(response, "Where Is My Order?")
        self.assertContains(response, "Find an order")
        self.assertContains(response, "Include sold/completed")
        self.assertContains(response, "Bottleneck Timeline")
        self.assertContains(response, "Checklist Burndown by Load")
        self.assertContains(response, "Critical Path First Pass")
        self.assertContains(response, "Logistics data is loading in the background.")
        self.assertContains(response, "data-logistics-skeleton")
        self.assertContains(response, 'class="logistics-dashboard is-loading"')
        self.assertContains(response, "data-logistics-status")
        self.assertContains(response, 'aria-label="Interactive logistics flow map"')
        self.assertContains(response, "vendor/leaflet-1.9.4/leaflet.js")
        self.assertContains(response, "logistics_graph.js?v=logistics-map-layers-v1")
        self.assertContains(response, f'data-map-layers-url="{reverse("maplayers_active_layers")}"')
        self.assertContains(response, "data-logistics-map-modal")
        self.assertContains(response, "Thought bubble: shed, furniture PO, or load")
        self.assertContains(response, "not GPS tracking")
        self.assertNotContains(response, "cytoscape")
        self.assertContains(response, "Location Flow")
        self.assertContains(response, "Workload Planning")
        self.assertContains(response, 'id="logistics-scope"')
        self.assertContains(response, "Active Work")
        self.assertContains(response, "Received / History")
        self.assertContains(response, "Pipeline")
        self.assertContains(response, "Inventory + Pipeline")
        content = response.content.decode()
        self.assertLess(content.index('id="logistics-graph"'), content.index("Bottleneck Timeline"))

    def test_flow_map_uses_policy_compliant_tiles_without_recreating_the_base_map(self):
        source = (
            Path(__file__).resolve().parents[2]
            / "static"
            / "js"
            / "logistics_graph.js"
        ).read_text(encoding="utf-8")

        self.assertIn('"https://tile.openstreetmap.org/{z}/{x}/{y}.png"', source)
        self.assertIn("OpenStreetMap</a> contributors", source)
        self.assertIn('referrerPolicy: "strict-origin-when-cross-origin"', source)
        self.assertIn("flowLayer.clearLayers();", source)
        self.assertNotIn("if (leafletMap) leafletMap.remove();\n    graphEl.innerHTML", source)

    def test_data_includes_stable_shape_for_load_and_shed(self):
        load = self._load(pickup=date(2026, 7, 1))
        shed = self._shed("S100", load=load, customer_code="CUST1")

        response = self.client.get(reverse("logistics_graph_data"))
        self.assertEqual(response.status_code, 200)
        payload = response.json()

        self.assertIn(f"load:{load.id}", self._node_ids(payload))
        self.assertIn(f"shed:{shed.id}", self._node_ids(payload))
        self.assertIn("assigned_to_load", self._edge_types(payload))
        self.assertIn("pending_customer_delivery", self._edge_types(payload))
        self.assertIn("summary", payload)
        self.assertIn("burndown", payload)
        self.assertIn("critical_path", payload)
        self.assertEqual(
            set(payload["nodes"][0].keys()),
            {"id", "type", "label", "status", "url", "severity", "metadata"},
        )
        self.assertEqual(
            set(payload["edges"][0].keys()),
            {"id", "source", "target", "type", "label", "severity"},
        )

    def test_data_defaults_to_active_scope_and_all_scope_restores_history(self):
        active_load = self._load(num=1, pickup=date(2026, 7, 1))
        received_load = self._load(
            num=2, pickup=date(2026, 7, 2), received=date(2026, 7, 5)
        )
        active_shed = self._shed("ACTIVE", load=active_load)
        received_shed = self._shed("RECEIVED", load=received_load)

        payload = self.client.get(reverse("logistics_graph_data")).json()
        node_ids = self._node_ids(payload)
        self.assertIn(f"load:{active_load.id}", node_ids)
        self.assertIn(f"shed:{active_shed.id}", node_ids)
        self.assertNotIn(f"load:{received_load.id}", node_ids)
        self.assertNotIn(f"shed:{received_shed.id}", node_ids)

        all_payload = self.client.get(
            reverse("logistics_graph_data"), {"scope": "all"}
        ).json()
        all_node_ids = self._node_ids(all_payload)
        self.assertIn(f"load:{received_load.id}", all_node_ids)
        self.assertIn(f"shed:{received_shed.id}", all_node_ids)

        received_payload = self.client.get(
            reverse("logistics_graph_data"), {"scope": "received"}
        ).json()
        received_node_ids = self._node_ids(received_payload)
        self.assertIn(f"load:{received_load.id}", received_node_ids)
        self.assertIn(f"shed:{received_shed.id}", received_node_ids)
        self.assertNotIn(f"load:{active_load.id}", received_node_ids)

    def test_shed_status_pipeline_and_inventory_pipeline_filters(self):
        pipeline_to_order = self._shed("PIPE-TO-ORDER", status=Shed.Status.TO_ORDER)
        pipeline_ordered = self._shed("PIPE-ORDERED", status=Shed.Status.ORDERED)
        inventory = self._shed("PIPE-INVENTORY", status=Shed.Status.INVENTORY)
        wishlist = self._shed("PIPE-WISHLIST", status=Shed.Status.WISH_LIST)
        sold = self._shed("PIPE-SOLD", status=Shed.Status.SOLD)

        pipeline_payload = self.client.get(
            reverse("logistics_graph_data"), {"status": "pipeline"}
        ).json()
        pipeline_ids = self._node_ids(pipeline_payload)
        self.assertIn(f"shed:{pipeline_to_order.id}", pipeline_ids)
        self.assertIn(f"shed:{pipeline_ordered.id}", pipeline_ids)
        self.assertNotIn(f"shed:{inventory.id}", pipeline_ids)
        self.assertNotIn(f"shed:{wishlist.id}", pipeline_ids)

        both_payload = self.client.get(
            reverse("logistics_graph_data"), {"status": "inventory_pipeline"}
        ).json()
        both_ids = self._node_ids(both_payload)
        self.assertIn(f"shed:{pipeline_to_order.id}", both_ids)
        self.assertIn(f"shed:{pipeline_ordered.id}", both_ids)
        self.assertIn(f"shed:{inventory.id}", both_ids)
        self.assertNotIn(f"shed:{wishlist.id}", both_ids)
        self.assertNotIn(f"shed:{sold.id}", both_ids)

        sold_payload = self.client.get(
            reverse("logistics_graph_data"), {"status": Shed.Status.SOLD}
        ).json()
        self.assertIn(f"shed:{sold.id}", self._node_ids(sold_payload))

    def test_unassigned_ordered_shed_is_warning_and_counted(self):
        shed = self._shed("S200")
        response = self.client.get(reverse("logistics_graph_data"), {"unassigned_only": "1"})
        payload = response.json()

        self.assertIn(f"shed:{shed.id}", self._node_ids(payload))
        self.assertGreaterEqual(payload["summary"]["unassigned"], 1)
        self.assertGreaterEqual(payload["summary"]["warnings"], 1)

    def test_unassigned_to_order_shed_is_load_ready_warning(self):
        shed = self._shed("S201", status=Shed.Status.TO_ORDER)
        response = self.client.get(reverse("logistics_graph_data"), {"unassigned_only": "1"})
        payload = response.json()

        self.assertIn(f"shed:{shed.id}", self._node_ids(payload))
        self.assertTrue(
            any(
                row["id"] == f"shed:{shed.id}"
                and row["reason"] == "Load-ready shed is not assigned to a load"
                for row in payload["critical_path"]
            )
        )
        self.assertFalse(
            any(
                row["id"] == f"shed:{shed.id}"
                and "needs to be ordered" in row["reason"]
                for row in payload["critical_path"]
            )
        )

    def test_inventory_shed_missing_load_is_not_unassigned_warning(self):
        shed = self._shed("INVNOLOAD", status=Shed.Status.INVENTORY)

        payload = self.client.get(reverse("logistics_graph_data")).json()
        warning_targets = {
            edge["target"]
            for edge in payload["edges"]
            if edge["type"] == "warning"
        }

        self.assertIn(f"shed:{shed.id}", self._node_ids(payload))
        self.assertNotIn(f"shed:{shed.id}", warning_targets)
        self.assertEqual(payload["summary"]["unassigned"], 0)

        unassigned_payload = self.client.get(reverse("logistics_graph_data"), {"unassigned_only": "1"}).json()
        self.assertNotIn(f"shed:{shed.id}", self._node_ids(unassigned_payload))

    def test_mixed_item_types_are_represented(self):
        load = self._load(pickup=date(2026, 7, 1))
        shed = self._shed("S300", load=load)
        structure = ShadeStructure.objects.create(
            serial="CL26001",
            customer_code="CUST2",
            width="12",
            length="16",
            structure_style=ShadeStructure.StructureStyle.PAVILION,
            shape=ShadeStructure.Shape.RECTANGLE,
            load=load,
        )
        extra = ExtraLoadItem.objects.create(
            name="Berlin Gardens set",
            category=ExtraLoadItem.Category.FURNITURE,
            load=load,
        )
        part = ShedShipmentPart.objects.create(
            shed=shed,
            part_name="porch",
            width="4",
            length="10",
            load=load,
        )

        payload = self.client.get(reverse("logistics_graph_data")).json()
        node_ids = self._node_ids(payload)

        self.assertIn(f"shed:{shed.id}", node_ids)
        self.assertIn(f"shade_structure:{structure.id}", node_ids)
        self.assertIn(f"extra_load_item:{extra.id}", node_ids)
        self.assertIn(f"shed_shipment_part:{part.id}", node_ids)

    def test_blocked_lot_move_adds_danger_warning(self):
        shed = self._shed("S400")
        from_zone = LotZone.objects.create(name="Logistics Graph Front Row")
        to_zone = LotZone.objects.create(name="Logistics Graph Delivery Staging")
        LotMoveTask.objects.create(
            shed=shed,
            from_zone=from_zone,
            to_zone=to_zone,
            status=LotMoveTask.Status.BLOCKED,
            reason="Access blocked",
            requested_by=self.user,
        )

        payload = self.client.get(reverse("logistics_graph_data")).json()
        danger_nodes = [node for node in payload["nodes"] if node["severity"] == "danger"]

        self.assertTrue(any("Blocked lot move" in node["label"] for node in danger_nodes))
        self.assertGreaterEqual(payload["summary"]["stuck"], 1)

    def test_load_validation_warning_is_included(self):
        load = self._load(pickup=date(2026, 7, 1))
        self._shed("LONG1", load=load, width="14", length="36")
        self._shed("LONG2", load=load, width="14", length="36")

        payload = self.client.get(reverse("logistics_graph_data")).json()

        self.assertGreaterEqual(payload["summary"]["warnings"], 1)
        self.assertTrue(
            any(node["type"] == "warning" and "total length" in node["label"] for node in payload["nodes"])
        )

    def test_store_group_user_only_sees_their_store_items(self):
        marietta = self._store("Logistics Test Marietta")
        canton = self._store("Logistics Test Canton")
        group = Group.objects.create(name="Store: Logistics Test Marietta")
        self.user.groups.add(group)
        visible = self._shed("VISIBLE", store=marietta)
        hidden = self._shed("HIDDEN", store=canton)

        payload = self.client.get(reverse("logistics_graph_data")).json()
        node_ids = self._node_ids(payload)

        self.assertIn(f"shed:{visible.id}", node_ids)
        self.assertNotIn(f"shed:{hidden.id}", node_ids)
        self.assertIn(f"store:{marietta.id}", node_ids)
        self.assertNotIn(f"store:{canton.id}", node_ids)

    def test_filters_by_status_customer_and_date(self):
        matching_load = self._load(num=1, pickup=date(2026, 7, 1))
        other_load = self._load(num=2, pickup=date(2026, 8, 1))
        matching = self._shed("MATCH", load=matching_load, customer_code="ABC123", status=Shed.Status.ORDERED)
        other = self._shed("OTHER", load=other_load, customer_code="XYZ999", status=Shed.Status.INVENTORY)

        payload = self.client.get(
            reverse("logistics_graph_data"),
            {
                "status": Shed.Status.ORDERED,
                "customer": "ABC",
                "date_from": "2026-07-01",
                "date_to": "2026-07-31",
            },
        ).json()
        node_ids = self._node_ids(payload)

        self.assertIn(f"shed:{matching.id}", node_ids)
        self.assertNotIn(f"shed:{other.id}", node_ids)

    def test_checklist_burndown_and_critical_path_are_reported(self):
        load = self._load(num=1, pickup=date(2026, 7, 1))
        shed = self._shed("CPM1", load=load, status=Shed.Status.ORDERED)
        template = ChecklistTemplate.objects.create(
            name="Logistics CPM Checklist",
            target_type=ChecklistTemplate.TargetType.SHED,
            category_key=shed.style,
            checklist_type=shed.checklist_type,
        )
        item_done = ChecklistTemplateItem.objects.create(
            template=template,
            label="Done task",
            sort_order=1,
        )
        ChecklistTemplateItem.objects.create(
            template=template,
            label="Open task",
            sort_order=2,
        )
        ChecklistItemState.objects.create(
            template_item=item_done,
            content_type=ContentType.objects.get_for_model(Shed),
            object_id=shed.id,
            is_completed=True,
        )

        payload = self.client.get(reverse("logistics_graph_data")).json()
        shed_node = next(node for node in payload["nodes"] if node["id"] == f"shed:{shed.id}")
        load_burndown = next(row for row in payload["burndown"] if row["load_id"] == load.id)

        self.assertEqual(shed_node["metadata"]["checklist"]["total"], 2)
        self.assertEqual(shed_node["metadata"]["checklist"]["completed"], 1)
        self.assertEqual(shed_node["metadata"]["checklist"]["open"], 1)
        self.assertEqual(load_burndown["total"], 2)
        self.assertEqual(load_burndown["completed"], 1)
        self.assertEqual(load_burndown["open"], 1)
        self.assertGreaterEqual(payload["summary"]["critical_path_open"], 1)
        self.assertTrue(
            any(row["id"] == f"shed:{shed.id}" and row["checklist_open"] == 1 for row in payload["critical_path"])
        )

    def test_flow_map_answers_where_a_scheduled_lantz_shed_is(self):
        manufacturer = Manufacturer.objects.get(code="LANSTR")
        manufacturer.latitude = "40.087900"
        manufacturer.longitude = "-76.184400"
        manufacturer.save(update_fields=["latitude", "longitude"])
        store = self._store("Logistics Test Easton")
        store.latitude = "40.688400"
        store.longitude = "-75.220700"
        store.save(update_fields=["latitude", "longitude"])
        load = self._load(num=44, pickup=date(2027, 1, 15))
        shed = self._shed("LS279999", load=load, store=store, customer_code="FINDME")

        payload = self.client.get(reverse("logistics_graph_data"), {"q": "FINDME"}).json()
        flow = payload["flow_map"]
        order = next(row for row in flow["orders"] if row["id"] == f"shed:{shed.id}")

        self.assertEqual(order["stage"], "scheduled")
        self.assertEqual(order["last_known"], "Lantz Structures")
        self.assertIn("2027-01-15", order["next_step"])
        self.assertEqual(order["route_labels"], ["Lantz Structures → Logistics Test Easton"])
        self.assertTrue(
            any(
                route["source"] == f"manufacturer:{manufacturer.id}"
                and route["target"] == f"store:{store.id}"
                for route in flow["routes"]
            )
        )

    def test_flow_map_infers_in_transit_from_pickup_without_receipt(self):
        store = self._store("Logistics Test Hamburg")
        load = self._load(num=45, pickup=date(2025, 1, 15))
        shed = self._shed("LS250001", load=load, store=store)

        flow = self.client.get(reverse("logistics_graph_data"), {"q": shed.serial}).json()["flow_map"]
        order = next(row for row in flow["orders"] if row["id"] == f"shed:{shed.id}")

        self.assertEqual(order["stage"], "in_transit")
        self.assertIn("In transit from Lantz Structures", order["last_known"])
        self.assertIn("Receive 2026 Load #45", order["next_step"])

    def test_flow_map_hides_unreferenced_inactive_vendor_and_keeps_history(self):
        inactive = Manufacturer.objects.create(
            code="INACTMAP", name="Inactive Map Vendor", active=False
        )
        store = self._store("Logistics Test Inactive Vendor")
        received_load = self._load(
            num=46, pickup=date(2026, 1, 15), received=date(2026, 1, 22)
        )
        self._shed(
            "INACTMAP1",
            load=received_load,
            store=store,
            manufacturer=inactive,
        )

        active_locations = {
            location["id"]
            for location in self.client.get(reverse("logistics_graph_data")).json()["flow_map"]["locations"]
        }
        history_flow = self.client.get(
            reverse("logistics_graph_data"), {"scope": "all"}
        ).json()["flow_map"]
        history_locations = {location["id"] for location in history_flow["locations"]}

        self.assertNotIn(f"manufacturer:{inactive.id}", active_locations)
        self.assertIn(f"manufacturer:{inactive.id}", history_locations)
        self.assertTrue(
            any(
                route["source"] == f"manufacturer:{inactive.id}"
                for route in history_flow["routes"]
            )
        )

    def test_flow_map_uses_country_lane_for_shade_structures(self):
        structure = ShadeStructure.objects.create(
            serial="CL27001",
            customer_code="SHADE1",
            width="12",
            length="16",
            structure_style=ShadeStructure.StructureStyle.PAVILION,
            shape=ShadeStructure.Shape.RECTANGLE,
        )

        flow = self.client.get(reverse("logistics_graph_data"), {"q": "SHADE1"}).json()["flow_map"]
        order = next(row for row in flow["orders"] if row["id"] == f"shade_structure:{structure.id}")

        self.assertEqual(order["manufacturer_labels"], ["Country Lane"])
        self.assertEqual(order["last_known"], "Country Lane")

    def test_flow_map_uses_lanco_for_gr_sheds(self):
        shed = self._shed("GR270001", customer_code="LANCO1")

        flow = self.client.get(
            reverse("logistics_graph_data"), {"q": "LANCO1"}
        ).json()["flow_map"]
        order = next(row for row in flow["orders"] if row["id"] == f"shed:{shed.id}")

        self.assertEqual(order["manufacturer_labels"], ["LANCO"])
        self.assertEqual(order["last_known"], "LANCO")

    def test_flow_map_uses_extra_load_po_vendor(self):
        item = ExtraLoadItem.objects.create(
            name="Dining Set",
            serial="BG-100",
            customer_code="EXTRA1",
        )
        POLineItem.objects.create(
            extra_load_item=item,
            sku="P0-1000",
            quantity=1,
            vendor="Berlin Gardens",
        )

        flow = self.client.get(
            reverse("logistics_graph_data"), {"q": "P0-1000"}
        ).json()["flow_map"]
        order = next(
            row
            for row in flow["orders"]
            if row["id"] == f"extra_load_item:{item.id}"
        )

        self.assertEqual(order["manufacturer_labels"], ["Berlin Gardens"])
        self.assertEqual(order["last_known"], "Berlin Gardens")

    def test_flow_map_adds_load_bubbles_and_vendor_work_progress(self):
        manufacturer = Manufacturer.objects.get(code="LANSTR")
        manufacturer.latitude = "40.087900"
        manufacturer.longitude = "-76.184400"
        manufacturer.save(update_fields=["latitude", "longitude"])
        LeadTime.objects.create(
            manufacturer=manufacturer,
            product_line="Sheds",
            leadtime_units="wks",
            lead_time="4",
        )
        store = self._store("Logistics Bubble Store")
        store.latitude = "40.688400"
        store.longitude = "-75.220700"
        store.save(update_fields=["latitude", "longitude"])
        ordered_date = date.today() - timedelta(days=14)
        load = self._load(num=77, pickup=date.today() + timedelta(days=7))
        shed = self._shed(
            "LS-BUBBLE-1",
            load=load,
            manufacturer=manufacturer,
            store=store,
            order_date=ordered_date,
        )
        furniture = ExtraLoadItem.objects.create(
            name="Bubble Patio Set",
            category=ExtraLoadItem.Category.FURNITURE,
            manufacturer=manufacturer,
            store=store,
        )
        POLineItem.objects.create(
            extra_load_item=furniture,
            sku="BUBBLE-PO",
            quantity=1,
            vendor="LANSTR",
            order_date=ordered_date,
        )
        stock_shed = self._shed(
            "LS-BUBBLE-STOCK",
            status=Shed.Status.INVENTORY,
            manufacturer=manufacturer,
            store=store,
        )

        flow = self.client.get(reverse("logistics_graph_data")).json()["flow_map"]
        load_bubble = next(
            bubble for bubble in flow["bubbles"] if bubble["kind"] == "load"
        )
        self.assertEqual(load_bubble["label"], "Load #77")
        self.assertEqual(
            load_bubble["position"]["location_id"], f"manufacturer:{manufacturer.id}"
        )
        self.assertEqual(load_bubble["contents"][0]["id"], f"shed:{shed.id}")
        stock_bubble = next(
            bubble
            for bubble in flow["bubbles"]
            if bubble["kind"] == "item" and bubble["label"] == stock_shed.serial
        )
        self.assertEqual(stock_bubble["bubble_type"], "shed")
        self.assertEqual(stock_bubble["position"]["location_id"], f"store:{store.id}")

        vendor = next(
            location
            for location in flow["locations"]
            if location["id"] == f"manufacturer:{manufacturer.id}"
        )
        furniture_work = next(
            row for row in vendor["vendor_work"] if row["id"] == f"extra_load_item:{furniture.id}"
        )
        self.assertEqual(furniture_work["type_label"], "Furniture PO")
        self.assertEqual(furniture_work["percent_elapsed"], 50)

    def test_sold_sheds_are_hidden_until_completed_is_requested(self):
        sold = self._shed("SOLD100", status=Shed.Status.SOLD)

        current_payload = self.client.get(reverse("logistics_graph_data"), {"q": sold.serial}).json()
        completed_payload = self.client.get(
            reverse("logistics_graph_data"),
            {"q": sold.serial, "include_completed": "1"},
        ).json()

        self.assertNotIn(f"shed:{sold.id}", self._node_ids(current_payload))
        self.assertIn(f"shed:{sold.id}", self._node_ids(completed_payload))
        completed_order = next(
            row
            for row in completed_payload["flow_map"]["orders"]
            if row["id"] == f"shed:{sold.id}"
        )
        self.assertEqual(completed_order["stage"], "completed")

    def test_where_is_my_order_search_accepts_load_label(self):
        matching_load = self._load(num=44, pickup=date(2027, 1, 15))
        other_load = self._load(num=45, pickup=date(2027, 1, 22))
        matching = self._shed("LOADMATCH", load=matching_load)
        other = self._shed("LOADOTHER", load=other_load)

        payload = self.client.get(
            reverse("logistics_graph_data"),
            {"q": "2026 Load #44"},
        ).json()

        self.assertIn(f"shed:{matching.id}", self._node_ids(payload))
        self.assertNotIn(f"shed:{other.id}", self._node_ids(payload))

    def test_where_is_my_order_search_accepts_year_load_number(self):
        matching_load = self._load(num=44, pickup=date(2027, 1, 15))
        prior_year_load = TruckLoad.objects.create(year=2025, load_number=44)
        matching = self._shed("LOADMATCH", load=matching_load)
        prior_year = self._shed("LOADPRIOR", load=prior_year_load)

        payload = self.client.get(
            reverse("logistics_graph_data"),
            {"q": "2026-44"},
        ).json()

        self.assertIn(f"shed:{matching.id}", self._node_ids(payload))
        self.assertNotIn(f"shed:{prior_year.id}", self._node_ids(payload))

    def test_where_is_my_order_search_accepts_explicit_load_number(self):
        current_load = self._load(num=44, pickup=date(2027, 1, 15))
        prior_year_load = TruckLoad.objects.create(year=2025, load_number=44)
        current = self._shed("LOADCURRENT", load=current_load)
        prior_year = self._shed("LOADPRIOR", load=prior_year_load)

        payload = self.client.get(
            reverse("logistics_graph_data"),
            {"q": "Load #44"},
        ).json()

        self.assertIn(f"shed:{current.id}", self._node_ids(payload))
        self.assertIn(f"shed:{prior_year.id}", self._node_ids(payload))

    def test_order_search_does_not_treat_customer_digits_as_a_load(self):
        unrelated_load = self._load(num=123, pickup=date(2027, 1, 15))
        matching = self._shed("CUSTOMER-MATCH", customer_code="ABC123")
        unrelated = self._shed("UNRELATED-LOAD", load=unrelated_load)

        payload = self.client.get(
            reverse("logistics_graph_data"),
            {"q": "ABC123"},
        ).json()

        self.assertIn(f"shed:{matching.id}", self._node_ids(payload))
        self.assertNotIn(f"shed:{unrelated.id}", self._node_ids(payload))

    def test_order_search_does_not_treat_sku_digits_as_a_load(self):
        unrelated_load = self._load(num=1000, pickup=date(2027, 1, 15))
        matching = ExtraLoadItem.objects.create(name="Matching furniture")
        POLineItem.objects.create(
            extra_load_item=matching,
            sku="P0-1000",
            quantity=1,
            vendor="Berlin Gardens",
        )
        unrelated = ExtraLoadItem.objects.create(
            name="Unrelated load item",
            load=unrelated_load,
        )

        payload = self.client.get(
            reverse("logistics_graph_data"),
            {"q": "P0-1000"},
        ).json()

        self.assertIn(f"extra_load_item:{matching.id}", self._node_ids(payload))
        self.assertNotIn(
            f"extra_load_item:{unrelated.id}",
            self._node_ids(payload),
        )

    def test_text_search_does_not_match_internal_load_id(self):
        internal_id_load = TruckLoad.objects.create(
            id=123,
            year=2026,
            load_number=77,
            pickup_date=date(2027, 1, 15),
        )
        unrelated = self._shed("INTERNAL-ID", load=internal_id_load)

        payload = self.client.get(
            reverse("logistics_graph_data"),
            {"q": "Load #123"},
        ).json()

        self.assertNotIn(f"shed:{unrelated.id}", self._node_ids(payload))

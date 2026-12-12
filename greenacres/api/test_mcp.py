"""Tests for the read-only CrossCut MCP endpoint and its tools."""

from __future__ import annotations

import json
from datetime import timedelta
from decimal import Decimal
from unittest import skipUnless

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from inventory.models import (
    ExtraLoadItem,
    POLineItem,
    Shed,
    ShedStatusLog,
    TruckLoad,
)
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient
from stores.models import Store

from .mcp.recent_work import HAS_SALE_TYPE

URL = "/api/mcp/"


def _days_ago(n: int):
    return timezone.localdate() - timedelta(days=n)


def make_shed(**overrides) -> Shed:
    values = {
        "width": "10",
        "length": "12",
        "style": Shed.Style.DUTCH_BARN,
        "siding_painted": True,
        "siding_color": Shed.Color.BARN_RED,
        "trim_color": Shed.Color.WHITE,
        "roofing_color": Shed.RoofingColor.DUAL_BLACK,
        "status": Shed.Status.INVENTORY,
        "customer_code": "GAGA",
    }
    values.update(overrides)
    return Shed.objects.create(**values)


def log_status(shed: Shed, old: str, new: str, days_ago: int) -> None:
    entry = ShedStatusLog.objects.create(shed=shed, old_status=old, new_status=new)
    ShedStatusLog.objects.filter(pk=entry.pk).update(
        timestamp=timezone.now() - timedelta(days=days_ago)
    )


def stock_sale(days_ago: int, **shed_kwargs) -> Shed:
    """A stock shed that moved Inventory -> Sold ``days_ago`` days ago."""
    shed = make_shed(status=Shed.Status.SOLD, **shed_kwargs)
    log_status(shed, Shed.Status.INVENTORY, Shed.Status.SOLD, days_ago)
    return shed


class McpTestCase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("claude", password="x")
        self.token = Token.objects.create(user=self.user)
        self.client = APIClient()
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.token.key}")
        self._id = 0

    def rpc(self, method: str, params: dict | None = None, client=None):
        self._id += 1
        body = {"jsonrpc": "2.0", "id": self._id, "method": method}
        if params is not None:
            body["params"] = params
        return (client or self.client).post(URL, body, format="json")

    def call_tool(self, name: str, **arguments) -> dict:
        response = self.rpc("tools/call", {"name": name, "arguments": arguments})
        self.assertEqual(response.status_code, 200, response.content)
        result = response.json()["result"]
        self.assertFalse(result["isError"], result)
        # content text and structuredContent must agree
        self.assertEqual(
            json.loads(result["content"][0]["text"]), result["structuredContent"]
        )
        return result["structuredContent"]


class ProtocolTests(McpTestCase):
    def test_requires_token(self):
        response = APIClient().post(
            URL, {"jsonrpc": "2.0", "id": 1, "method": "ping"}, format="json"
        )
        self.assertIn(response.status_code, (401, 403))

    def test_rejects_session_only_login(self):
        client = APIClient()
        client.force_login(self.user)
        response = client.post(
            URL, {"jsonrpc": "2.0", "id": 1, "method": "ping"}, format="json"
        )
        self.assertIn(response.status_code, (401, 403))

    def test_initialize_echoes_supported_version(self):
        result = self.rpc("initialize", {"protocolVersion": "2025-03-26"}).json()[
            "result"
        ]
        self.assertEqual(result["protocolVersion"], "2025-03-26")
        self.assertEqual(result["serverInfo"]["name"], "crosscut")
        self.assertIn("tools", result["capabilities"])

    def test_initialize_unknown_version_falls_back_to_newest(self):
        result = self.rpc("initialize", {"protocolVersion": "1999-01-01"}).json()[
            "result"
        ]
        self.assertEqual(result["protocolVersion"], "2025-06-18")

    def test_initialized_notification_gets_202(self):
        response = self.client.post(
            URL,
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            format="json",
        )
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.content, b"")

    def test_ping(self):
        self.assertEqual(self.rpc("ping").json()["result"], {})

    def test_tools_list(self):
        tools = self.rpc("tools/list").json()["result"]["tools"]
        self.assertEqual(
            {t["name"] for t in tools},
            {
                "get_recent_truck_loads",
                "get_recent_sheds",
                "get_extra_load_items",
                "recommend_stock_shed_orders",
            },
        )
        for tool in tools:
            self.assertEqual(tool["inputSchema"]["type"], "object")
            self.assertTrue(tool["annotations"]["readOnlyHint"])

    def test_unknown_method(self):
        self.assertEqual(self.rpc("nope").json()["error"]["code"], -32601)

    def test_unknown_tool(self):
        response = self.rpc(
            "tools/call", {"name": "delete_everything", "arguments": {}}
        )
        self.assertEqual(response.json()["error"]["code"], -32602)

    def test_invalid_json(self):
        response = self.client.post(
            URL, data="{not json", content_type="application/json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"]["code"], -32700)

    def test_bad_arguments_are_reported_as_tool_errors(self):
        for arguments in (
            {"days": 0},
            {"days": "soon"},
            {"nope": 1},
            {"limit": 10_000},
        ):
            result = self.rpc(
                "tools/call", {"name": "get_recent_truck_loads", "arguments": arguments}
            ).json()["result"]
            self.assertTrue(result["isError"], arguments)

    def test_batch(self):
        body = [
            {"jsonrpc": "2.0", "id": 1, "method": "ping"},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "ping"},
        ]
        responses = self.client.post(URL, body, format="json").json()
        self.assertEqual([r["id"] for r in responses], [1, 2])

    def test_get_not_allowed(self):
        self.assertEqual(self.client.get(URL).status_code, 405)

    def test_foreign_origin_rejected(self):
        response = self.client.post(
            URL,
            {"jsonrpc": "2.0", "id": 1, "method": "ping"},
            format="json",
            HTTP_ORIGIN="https://evil.example",
        )
        self.assertEqual(response.status_code, 403)

    def test_read_only(self):
        """Calling every tool leaves the database untouched."""
        make_shed()
        before = (
            Shed.objects.count(),
            ShedStatusLog.objects.count(),
            TruckLoad.objects.count(),
        )
        for tool in (
            "get_recent_truck_loads",
            "get_recent_sheds",
            "get_extra_load_items",
            "recommend_stock_shed_orders",
        ):
            self.call_tool(tool)
        after = (
            Shed.objects.count(),
            ShedStatusLog.objects.count(),
            TruckLoad.objects.count(),
        )
        self.assertEqual(before, after)


class RecentLoadTests(McpTestCase):
    def test_window_and_attention_flags(self):
        stale = TruckLoad.objects.create(
            year=2025,
            load_number=1,
            ordered=True,
            order_date=_days_ago(300),
            pickup_date=_days_ago(280),
            received_date=_days_ago(270),
        )
        overdue = TruckLoad.objects.create(
            year=2026,
            load_number=2,
            ordered=True,
            order_date=_days_ago(40),
            pickup_date=_days_ago(30),
        )
        no_pickup = TruckLoad.objects.create(
            year=2026, load_number=3, ordered=True, order_date=_days_ago(2)
        )
        make_shed(status=Shed.Status.TO_ORDER, load=no_pickup)
        make_shed(status=Shed.Status.ORDERED, load=overdue, customer_code="C123")

        data = self.call_tool("get_recent_truck_loads", days=60)
        labels = [load["label"] for load in data["loads"]]
        self.assertNotIn(stale.__str__(), labels)
        self.assertEqual(labels, ["2026 Load #3", "2026 Load #2"])

        by_label = {load["label"]: load for load in data["loads"]}
        overdue_flags = " ".join(by_label["2026 Load #2"]["attention"])
        self.assertIn("30 days ago and still not received", overdue_flags)
        self.assertEqual(
            by_label["2026 Load #2"]["stage"], "picked_up_awaiting_receipt"
        )
        self.assertEqual(by_label["2026 Load #2"]["counts"]["customer_sheds"], 1)
        flags = " ".join(by_label["2026 Load #3"]["attention"])
        self.assertIn("no pickup date", flags)
        self.assertIn("still To Order", flags)

    def test_include_received_false(self):
        TruckLoad.objects.create(
            year=2026,
            load_number=9,
            ordered=True,
            order_date=_days_ago(20),
            pickup_date=_days_ago(10),
            received_date=_days_ago(5),
        )
        data = self.call_tool("get_recent_truck_loads", include_received=False)
        self.assertEqual(data["loads"], [])


class RecentShedTests(McpTestCase):
    def test_pipeline_and_flags(self):
        loose = make_shed(status=Shed.Status.TO_ORDER)
        old_inv = make_shed(status=Shed.Status.INVENTORY)
        log_status(old_inv, Shed.Status.ORDERED, Shed.Status.INVENTORY, 200)
        aged = make_shed(status=Shed.Status.INVENTORY, order_date=_days_ago(10))
        log_status(aged, Shed.Status.ORDERED, Shed.Status.INVENTORY, 150)
        make_shed(status=Shed.Status.WISH_LIST)

        data = self.call_tool("get_recent_sheds", days=30)
        serials = {s["serial"]: s for s in data["sheds"]}
        self.assertIn(loose.serial, serials)
        self.assertNotIn(old_inv.serial, serials)  # nothing recent about it
        self.assertEqual(len(data["sheds"]), 2)  # wish list excluded
        self.assertTrue(
            any(
                "not assigned to any load" in a
                for a in serials[loose.serial]["attention"]
            )
        )
        self.assertTrue(
            any("in inventory 150 days" in a for a in serials[aged.serial]["attention"])
        )

    def test_sale_type_and_kind_filter(self):
        stock = stock_sale(5)
        customer = make_shed(
            status=Shed.Status.SOLD, customer_code="SMITH1", order_date=_days_ago(20)
        )
        log_status(customer, Shed.Status.ORDERED, Shed.Status.SOLD, 3)

        data = self.call_tool("get_recent_sheds", status=["sold"])
        sale_types = {s["serial"]: s["sale_type"] for s in data["sheds"]}
        self.assertEqual(sale_types[stock.serial], "stock_sale")
        self.assertEqual(sale_types[customer.serial], "customer_order")

        only_customer = self.call_tool(
            "get_recent_sheds", status=["sold"], kind="customer"
        )
        self.assertEqual(
            [s["serial"] for s in only_customer["sheds"]], [customer.serial]
        )

    def test_only_needing_attention(self):
        fine = make_shed(status=Shed.Status.SOLD, order_date=_days_ago(3))
        loose = make_shed(status=Shed.Status.ORDERED, order_date=_days_ago(3))
        data = self.call_tool("get_recent_sheds", only_needing_attention=True)
        self.assertEqual([s["serial"] for s in data["sheds"]], [loose.serial])
        self.assertNotIn(fine.serial, [s["serial"] for s in data["sheds"]])


class ExtraLoadItemTests(McpTestCase):
    def test_attention_flags(self):
        loose = ExtraLoadItem.objects.create(name="Adirondack chairs")
        done_load = TruckLoad.objects.create(
            year=2026,
            load_number=4,
            ordered=True,
            order_date=_days_ago(30),
            pickup_date=_days_ago(12),
            received_date=_days_ago(8),
        )
        missed = ExtraLoadItem.objects.create(name="Picnic tables", load=done_load)
        POLineItem.objects.create(
            extra_load_item=missed, sku="PT-1", quantity=4, eta_date=_days_ago(9)
        )
        got = ExtraLoadItem.objects.create(
            name="Gliders", load=done_load, received_quantity=Decimal("2")
        )

        data = self.call_tool("get_extra_load_items")
        by_name = {i["name"]: i for i in data["items"]}
        self.assertNotIn("Gliders", by_name)  # received items hidden by default
        self.assertIn(
            "Not assigned to a load.", by_name["Adirondack chairs"]["attention"]
        )
        flags = " ".join(by_name["Picnic tables"]["attention"])
        self.assertIn(
            "load was received but this item is not", flags.lower().replace("its ", "")
        )
        self.assertIn("PO line PT-1 was due 9 days ago", flags)

        received = self.call_tool("get_extra_load_items", scope="received")
        self.assertEqual([i["name"] for i in received["items"]], ["Gliders"])
        self.assertEqual(loose.pk, by_name["Adirondack chairs"]["id"])
        self.assertEqual(got.pk, received["items"][0]["id"])


class StockRecommendationTests(McpTestCase):
    def rec(self, **kw) -> dict:
        return self.call_tool("recommend_stock_shed_orders", **kw)

    def models_in(self, data: dict, section: str) -> dict:
        return {e["model"]: e for e in data[section]}

    def test_recommends_models_that_sell_and_are_short(self):
        # 10x12 Dutch Barn: 4 stock sales in the window, 1 left on hand.
        for days in (10, 40, 80, 120):
            stock_sale(days)
        make_shed(status=Shed.Status.INVENTORY)

        data = self.rec()
        rec = self.models_in(data, "order_these")["10x12 Dutch Barn (painted)"]
        self.assertEqual(rec["demand"]["stock_sales"], 4)
        self.assertEqual(rec["supply"]["on_hand"], 1)
        # 4 sales / ~5.9 months * 3 months cover = ~2.03 -> want 2, have 1 -> order 1
        self.assertEqual(rec["target_stock"], 2)
        self.assertEqual(rec["suggested_order_qty"], 1)
        self.assertEqual(rec["confidence"], "medium")
        self.assertEqual(rec["invoice_code"], "SPDHB1012")
        self.assertEqual(
            rec["popular_colors"]["siding"][0], {"color": "Barn Red", "count": 4}
        )

    def test_pipeline_counts_as_supply(self):
        for days in (10, 40, 80, 120):
            stock_sale(days)
        make_shed(status=Shed.Status.ORDERED)
        make_shed(status=Shed.Status.TO_ORDER)
        make_shed(status=Shed.Status.WISH_LIST)  # an idea, not supply

        data = self.rec()
        # Wanting 2 and already having 2 on order/planned: nothing more to order.
        self.assertEqual(data["order_these"], [])
        self.assertEqual(data["totals"]["stock_on_order"], 2)
        # ...but a longer cover period does call for more.
        longer = self.rec(cover_months=6)
        rec = self.models_in(longer, "order_these")["10x12 Dutch Barn (painted)"]
        self.assertEqual(rec["supply"]["ordered"], 1)
        self.assertEqual(rec["supply"]["to_order"], 1)
        self.assertEqual(rec["supply"]["on_wish_list"], 1)
        self.assertEqual(rec["suggested_order_qty"], 2)  # want 4, have 2

    def test_single_sale_goes_to_watch_not_order(self):
        stock_sale(15, length="16")
        data = self.rec()
        self.assertEqual(data["order_these"], [])
        watch = self.models_in(data, "watch")["10x16 Dutch Barn (painted)"]
        self.assertEqual(watch["supply"]["total"], 0)
        self.assertEqual(watch["confidence"], "low")

    def test_sales_outside_window_are_ignored(self):
        stock_sale(200)
        stock_sale(210)
        data = self.rec(lookback_days=180)
        self.assertEqual(data["totals"]["stock_sales_in_window"], 0)
        self.assertEqual(data["order_these"], [])
        wider = self.rec(lookback_days=365)
        self.assertEqual(wider["totals"]["stock_sales_in_window"], 2)

    def test_customer_orders_count_at_reduced_weight(self):
        for n in range(4):
            make_shed(
                status=Shed.Status.ORDERED,
                customer_code=f"CUST{n}",
                order_date=_days_ago(10 + n),
                width="12",
                length="20",
                style=Shed.Style.CAPE_COD,
                siding_painted=False,
            )
        data = self.rec()
        rec = self.models_in(data, "order_these")["12x20 Cape Cod (vinyl)"]
        self.assertEqual(rec["demand"]["customer_orders"], 4)
        self.assertEqual(rec["demand"]["stock_sales"], 0)
        # weighted 4 * 0.5 = 2 per ~5.9 months
        self.assertAlmostEqual(
            rec["demand"]["weighted_units_per_month"], 0.34, places=2
        )
        full = self.rec(customer_order_weight=1)
        self.assertGreater(
            self.models_in(full, "order_these")["12x20 Cape Cod (vinyl)"]["demand"][
                "weighted_units_per_month"
            ],
            rec["demand"]["weighted_units_per_month"],
        )

    def test_overstock_and_dead_stock(self):
        # Models that sold, but we hold far too many.
        for days in (20, 90):
            stock_sale(days, width="8", length="10")
        for _ in range(6):
            make_shed(status=Shed.Status.INVENTORY, width="8", length="10")
        # Never sold at all, sitting there.
        aged = make_shed(
            status=Shed.Status.INVENTORY,
            width="14",
            length="28",
            style=Shed.Style.CLASSIC,
        )
        log_status(aged, Shed.Status.ORDERED, Shed.Status.INVENTORY, 200)

        data = self.rec()
        over = self.models_in(data, "overstocked")["8x10 Dutch Barn (painted)"]
        self.assertGreaterEqual(over["excess_units"], 4)
        dead = self.models_in(data, "no_recent_demand")["14x28 Classic (painted)"]
        self.assertEqual(dead["oldest_on_hand_days"], 200)
        self.assertEqual(dead["supply"]["total"], 1)

    def test_customer_held_inventory_is_not_free_stock(self):
        make_shed(status=Shed.Status.INVENTORY, customer_code="HELD1")
        data = self.rec()
        self.assertEqual(data["totals"]["stock_on_hand"], 0)

    def test_received_on_po_is_not_pipeline(self):
        from inventory.models import POShippingShedLink

        shed = make_shed(status=Shed.Status.ORDERED)
        POShippingShedLink.objects.create(
            shed=shed,
            po_number="PO1",
            normalized_po_number="PO1",
            received_quantity=Decimal("1"),
        )
        make_shed(status=Shed.Status.ORDERED)
        self.assertEqual(self.rec()["totals"]["stock_on_order"], 1)

    def test_store_target_warning(self):
        # Migrations may seed stores, so set the targets explicitly.
        Store.objects.update(stock_shed_target=0)
        Store.objects.update_or_create(
            code="marietta", defaults={"name": "Marietta", "stock_shed_target": 1}
        )
        for days in (5, 25, 45, 65, 85):
            stock_sale(days)
        data = self.rec()
        self.assertEqual(data["totals"]["store_stock_shed_target"], 1)
        self.assertTrue(any("combined target of 1" in n for n in data["notes"]))

    def test_argument_limits(self):
        for arguments in (
            {"lookback_days": 5},
            {"cover_months": 0},
            {"customer_order_weight": 2},
        ):
            result = self.rpc(
                "tools/call",
                {"name": "recommend_stock_shed_orders", "arguments": arguments},
            ).json()["result"]
            self.assertTrue(result["isError"], arguments)


class QueryScalingTests(McpTestCase):
    """Query counts must not grow with the amount of data (no N+1)."""

    def _count(self, tool: str) -> int:
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        args = (
            {"lookback_days": 365}
            if tool == "recommend_stock_shed_orders"
            else {"days": 365}
        )
        with CaptureQueriesContext(connection) as ctx:
            self.call_tool(tool, **args)
        return len(ctx)

    def _add_work(self, start: int, n: int) -> None:
        for i in range(start, start + n):
            load = TruckLoad.objects.create(
                year=2026,
                load_number=i,
                ordered=True,
                order_date=_days_ago(20),
                pickup_date=_days_ago(10),
            )
            for _ in range(3):
                make_shed(
                    status=Shed.Status.ORDERED, load=load, order_date=_days_ago(15)
                )
            item = ExtraLoadItem.objects.create(name=f"Item {i}", load=load)
            POLineItem.objects.create(extra_load_item=item, sku=f"S{i}", quantity=1)
            stock_sale(5 + i)

    def test_tools_do_not_n_plus_one(self):
        tools = (
            "get_recent_truck_loads",
            "get_recent_sheds",
            "get_extra_load_items",
            "recommend_stock_shed_orders",
        )
        self._add_work(1, 2)
        small = {tool: self._count(tool) for tool in tools}
        self._add_work(10, 10)
        large = {tool: self._count(tool) for tool in tools}
        self.assertEqual(small, large)


@skipUnless(HAS_SALE_TYPE, "Shed.sale_type not available in this checkout")
class ExplicitSaleTypeTests(McpTestCase):
    """An explicit Shed.sale_type wins over the status-log inference."""

    def test_explicit_sale_type_beats_inference(self):
        # Went Inventory -> Sold, but explicitly recorded as a customer order.
        wrongly_inferred = stock_sale(10, width="8", length="8")
        Shed.objects.filter(pk=wrongly_inferred.pk).update(
            sale_type=Shed.SaleType.CUSTOMER_ORDER
        )
        # Never in Inventory, but explicitly recorded as a stock sale.
        explicit = make_shed(status=Shed.Status.SOLD, width="6", length="6")
        Shed.objects.filter(pk=explicit.pk).update(sale_type=Shed.SaleType.STOCK)
        log_status(explicit, Shed.Status.ORDERED, Shed.Status.SOLD, 12)
        # Unknown falls back to the status log.
        stock_sale(14, width="10", length="10")

        data = self.call_tool("recommend_stock_shed_orders", min_evidence=1)
        models = {
            e["model"]: e["demand"]["stock_sales"]
            for section in ("order_these", "watch")
            for e in data[section]
        }
        self.assertNotIn("8x8 Dutch Barn (painted)", models)
        self.assertEqual(models["6x6 Dutch Barn (painted)"], 1)
        self.assertEqual(models["10x10 Dutch Barn (painted)"], 1)

        sold = self.call_tool("get_recent_sheds", status=["sold"])["sheds"]
        kinds = {s["serial"]: s["sale_type"] for s in sold}
        self.assertEqual(kinds[wrongly_inferred.serial], "customer_order")
        self.assertEqual(kinds[explicit.serial], "stock_sale")

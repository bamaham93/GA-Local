# CrossCut MCP endpoint

A small, **read-only** [Model Context Protocol](https://modelcontextprotocol.io)
server built into the CrossCut API. It lets an AI assistant look at recent
truck loads, sheds and extra load items, and recommend which stock sheds to
order. It never writes to the database.

- **URL:** `POST /api/mcp/` (JSON-RPC 2.0, MCP "Streamable HTTP", JSON replies only)
- **Auth:** the same API token as the REST API: `Authorization: Token <key>`
  (get one from `POST /api/auth/token/`). Session logins are not accepted.
- **Code:** `greenacres/api/mcp/` (protocol, tools, recent work, stock planning)
  and `greenacres/api/mcp_views.py`. Tests: `greenacres/api/test_mcp.py`.

## Tools

| Tool | What it answers |
| --- | --- |
| `get_recent_truck_loads` | Loads ordered, picked up, received or scheduled recently, with their sheds and an `attention` list (picked up but never received, ordered with no pickup date, sheds still To Order on an ordered load, ...). |
| `get_recent_sheds` | Sheds with a recent order/pickup date or status change, plus everything still To Order or Ordered. Flags sheds not on a load, shed not received after pickup, aged inventory. Sold sheds are labelled `stock_sale` or `customer_order`. |
| `get_extra_load_items` | Open (or recently received) extra load items with PO lines, ETAs and pallet estimates; flags items not on a load, or still open on a received load. |
| `recommend_stock_shed_orders` | Which stock sheds to order and how many (see below). |

"Recent" is a rolling window (`days`, default 45) plus anything still open.
Every list tool takes a `limit`.

## How stock recommendations work

- **Stock shed** = customer code `GAGA`. Anything else is a customer order.
- A **model** is style + width + length + siding (painted/vinyl) + Deluxe (NED).
  Colors are shown as a hint, not part of the model.
- **Demand** (`lookback_days`, default 180): stock sales (Inventory -> Sold in
  the status log) count 1.0 each; customer orders (non-GAGA, ordered in the
  window) count `customer_order_weight` (default 0.5) each.
- **Supply:** stock on hand + Ordered + To Order (GAGA). Wish List is shown but
  not counted. Sheds already received on a PO are not counted as pipeline.
- **Target:** monthly demand x `cover_months` (default 3), rounded to whole
  sheds, with a floor of 1 for any model with at least `min_evidence` (2)
  sales/orders. **Suggested qty** = target - supply.
- Output sections: `order_these`, `watch` (not enough evidence yet),
  `overstocked`, `no_recent_demand`, plus vendor order dates and totals against
  the stores' combined `stock_shed_target`.

Limits to keep in mind: seasonality is not modelled; sales from before status
logging started are not counted; lead time is whatever you put in
`cover_months`.

## Connecting a client

Claude Code (token goes in a header; note the scheme is `Token`, not `Bearer`):

```
claude mcp add --transport http crosscut http://<crosscut-host>:8000/api/mcp/ \
  --header "Authorization: Token <your-api-token>"
```

Quick check from a shell:

```
curl -s http://<crosscut-host>:8000/api/mcp/ \
  -H "Authorization: Token <your-api-token>" -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```

Claude.ai's built-in custom connectors need OAuth and a publicly reachable
HTTPS URL, which this endpoint does not provide; use a client that can send a
custom header (Claude Code, or a bridge such as `mcp-remote`).

Treat the token like a password: the tools expose customer codes and order
details. Use a dedicated read-only user for it.

"""MCP tool registry: names, descriptions, input schemas and argument checks."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from inventory.models import Shed

from . import recent_work, stock_planning


class ToolInputError(ValueError):
    """Raised for bad tool arguments; reported to the model as a tool error."""


@dataclass(frozen=True)
class Tool:
    name: str
    title: str
    description: str
    properties: dict[str, dict]
    handler: Callable[..., dict]

    @property
    def input_schema(self) -> dict:
        return {
            "type": "object",
            "properties": self.properties,
            "additionalProperties": False,
        }

    def describe(self) -> dict:
        return {
            "name": self.name,
            "title": self.title,
            "description": self.description,
            "inputSchema": self.input_schema,
            "annotations": {
                "readOnlyHint": True,
                "destructiveHint": False,
                "idempotentHint": True,
                "openWorldHint": False,
            },
        }

    def run(self, arguments: dict, user) -> dict:
        return self.handler(**self.clean_arguments(arguments))

    def clean_arguments(self, arguments: dict) -> dict:
        unknown = sorted(set(arguments) - set(self.properties))
        if unknown:
            raise ToolInputError(
                f"Unknown argument(s): {', '.join(unknown)}. "
                f"Allowed: {', '.join(self.properties)}."
            )
        cleaned = {}
        for name, spec in self.properties.items():
            cleaned[name] = _coerce(
                name, arguments.get(name, spec.get("default")), spec
            )
        return cleaned


def _coerce(name: str, value: Any, spec: dict) -> Any:
    if value is None:
        return None
    kind = spec["type"]
    if kind in ("integer", "number"):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ToolInputError(f"{name} must be a number.")
        if kind == "integer":
            if value != int(value):
                raise ToolInputError(f"{name} must be a whole number.")
            value = int(value)
        low, high = spec.get("minimum"), spec.get("maximum")
        if (low is not None and value < low) or (high is not None and value > high):
            raise ToolInputError(f"{name} must be between {low} and {high}.")
        return value
    if kind == "boolean":
        if not isinstance(value, bool):
            raise ToolInputError(f"{name} must be true or false.")
        return value
    if kind == "string":
        allowed = spec.get("enum")
        if not isinstance(value, str) or (allowed and value not in allowed):
            raise ToolInputError(
                f"{name} must be one of: {', '.join(allowed)}."
                if allowed
                else f"{name} must be a string."
            )
        return value
    if kind == "array":
        item_spec = spec["items"]
        if not isinstance(value, list):
            raise ToolInputError(f"{name} must be a list.")
        return [_coerce(name, item, item_spec) for item in value]
    raise ToolInputError(f"{name}: unsupported type.")  # pragma: no cover


_STATUS_VALUES = [value for value, _label in Shed.Status.choices]
_STATUS_HELP = ", ".join(f"{value}={label}" for value, label in Shed.Status.choices)


def _days(default: int) -> dict:
    return {
        "type": "integer",
        "minimum": 1,
        "maximum": 365,
        "default": default,
        "description": f"How many days back count as recent (default {default}).",
    }


def _limit(default: int, maximum: int) -> dict:
    return {
        "type": "integer",
        "minimum": 1,
        "maximum": maximum,
        "default": default,
        "description": f"Maximum records to return (default {default}).",
    }


TOOLS: tuple[Tool, ...] = (
    Tool(
        name="get_recent_truck_loads",
        title="Recent truck loads",
        description=(
            "Truck loads ordered, picked up or received recently, or scheduled "
            "ahead (plus undated loads for this year). Each load shows its stage, "
            "dates, sheds (stock vs customer), extra load item counts and an "
            "'attention' list of problems such as picked up but never received, "
            "ordered with no pickup date, or sheds still To Order on an ordered load."
        ),
        properties={
            "days": _days(45),
            "include_received": {
                "type": "boolean",
                "default": True,
                "description": "Set false to see only loads not yet received.",
            },
            "limit": _limit(25, 100),
        },
        handler=lambda days, include_received, limit: recent_work.recent_truck_loads(
            days=days, limit=limit, include_received=include_received
        ),
    ),
    Tool(
        name="get_recent_sheds",
        title="Recent sheds",
        description=(
            "Sheds with recent activity (order/pickup date or status change) plus "
            "everything still To Order or Ordered. Shows stock vs customer, load, "
            "status age, sale type for sold sheds, and an 'attention' list (not on "
            "a load, load picked up but shed not received, aged inventory). "
            "Wish List sheds are excluded unless requested."
        ),
        properties={
            "days": _days(45),
            "status": {
                "type": "array",
                "items": {"type": "string", "enum": _STATUS_VALUES},
                "description": f"Only these statuses ({_STATUS_HELP}).",
            },
            "kind": {
                "type": "string",
                "enum": ["all", "stock", "customer"],
                "default": "all",
                "description": "stock = GAGA-coded stock sheds; customer = everything else.",
            },
            "only_needing_attention": {
                "type": "boolean",
                "default": False,
                "description": "Return only sheds that have at least one attention flag.",
            },
            "limit": _limit(50, 200),
        },
        handler=lambda days, status, kind, only_needing_attention, limit: recent_work.recent_sheds(
            days=days,
            limit=limit,
            statuses=status,
            kind=kind,
            only_needing_attention=only_needing_attention,
        ),
    ),
    Tool(
        name="get_extra_load_items",
        title="Extra load items",
        description=(
            "Extra load items (furniture, shade components, misc) that are open "
            "or recently received, on recent loads or not yet on any load. Shows "
            "PO lines and ETAs, pallet estimates, whether the item is on deck or "
            "packed inside a shed, and an 'attention' list (not on a load, load "
            "received but item not, PO ETA passed)."
        ),
        properties={
            "days": _days(45),
            "scope": {
                "type": "string",
                "enum": ["open", "received", "all"],
                "default": "open",
                "description": "open = not yet received (default); received; or all.",
            },
            "load_id": {
                "type": "integer",
                "minimum": 1,
                "description": "Only items on this truck load id (from get_recent_truck_loads).",
            },
            "limit": _limit(50, 200),
        },
        handler=lambda days, scope, load_id, limit: recent_work.extra_load_items(
            days=days, limit=limit, scope=scope, load_id=load_id
        ),
    ),
    Tool(
        name="recommend_stock_shed_orders",
        title="Stock shed order recommendations",
        description=(
            "Which stock sheds (GAGA) to order and how many. For each model "
            "(style, size, siding, Deluxe) it weighs recent stock sales and "
            "customer orders against what is in inventory and what is already "
            "To Order/Ordered, and returns: order_these (with suggested quantity, "
            "reasoning and popular colors), watch (too little evidence), "
            "overstocked, and no_recent_demand, plus vendor order dates and "
            "totals against the stores' stock target. Defaults suit a normal "
            "ordering decision; adjust cover_months for longer lead times."
        ),
        properties={
            "lookback_days": {
                "type": "integer",
                "minimum": 30,
                "maximum": 730,
                "default": 180,
                "description": "How far back to look at sales and orders (default 180).",
            },
            "cover_months": {
                "type": "number",
                "minimum": 0.5,
                "maximum": 12,
                "default": 3,
                "description": "Months of demand to keep covered, including vendor lead time (default 3).",
            },
            "customer_order_weight": {
                "type": "number",
                "minimum": 0,
                "maximum": 1,
                "default": 0.5,
                "description": "How much a customer order counts toward demand vs a stock sale (default 0.5).",
            },
            "min_evidence": {
                "type": "integer",
                "minimum": 1,
                "maximum": 20,
                "default": 2,
                "description": "Minimum sales+orders before a model is recommended rather than watched (default 2).",
            },
            "limit": _limit(25, 100),
        },
        handler=lambda lookback_days, cover_months, customer_order_weight, min_evidence, limit: (
            stock_planning.recommend_stock_orders(
                lookback_days=lookback_days,
                cover_months=cover_months,
                customer_order_weight=customer_order_weight,
                min_evidence=min_evidence,
                limit=limit,
            )
        ),
    ),
)

_BY_NAME = {tool.name: tool for tool in TOOLS}


def list_tools() -> list[dict]:
    return [tool.describe() for tool in TOOLS]


def get_tool(name: str) -> Tool | None:
    return _BY_NAME.get(name)

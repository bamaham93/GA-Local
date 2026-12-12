"""Minimal MCP server protocol (JSON-RPC 2.0) for CrossCut.

Implements just what a tools-only MCP server needs: ``initialize``,
``ping``, ``tools/list`` and ``tools/call`` plus the ``initialized``
notification. No resources, prompts, sampling or server-sent events.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from . import tools

logger = logging.getLogger(__name__)

SERVER_NAME = "crosscut"
SERVER_VERSION = "0.1.0"
# Newest first. The client's requested version is echoed back when we support
# it, otherwise we answer with our newest and let the client decide.
SUPPORTED_PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603

INSTRUCTIONS = (
    "CrossCut is the Green Acres Outdoor Living inventory and logistics system. "
    "All tools are read-only and focus on recent work. Stock sheds are the "
    "sheds coded to customer code GAGA; every other customer code is a "
    "customer order. Use recommend_stock_shed_orders for ordering advice, and "
    "get_recent_truck_loads / get_recent_sheds / get_extra_load_items to see "
    "what needs attention."
)


def _error(request_id: Any, code: int, message: str) -> dict:
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {"code": code, "message": message},
    }


def _result(request_id: Any, result: dict) -> dict:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def parse_body(raw: bytes | str) -> tuple[Any, dict | None]:
    """Decode a request body. Returns ``(payload, error_response)``."""
    try:
        return json.loads(raw), None
    except (TypeError, ValueError):
        return None, _error(None, PARSE_ERROR, "Parse error: body is not valid JSON.")


def handle_payload(payload: Any, user) -> tuple[Any, bool]:
    """Handle a decoded JSON-RPC payload (single message or batch).

    Returns ``(response, has_response)``. ``has_response`` is False when the
    payload only held notifications/responses, in which case the HTTP layer
    should answer 202 with no body.
    """
    if isinstance(payload, list):
        if not payload:
            return _error(None, INVALID_REQUEST, "Empty batch."), True
        responses = []
        for item in payload:
            response = _handle_message(item, user)
            if response is not None:
                responses.append(response)
        return (responses, True) if responses else (None, False)

    response = _handle_message(payload, user)
    return (response, response is not None)


def _handle_message(message: Any, user) -> dict | None:
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        return _error(None, INVALID_REQUEST, "Not a JSON-RPC 2.0 message.")

    method = message.get("method")
    has_id = "id" in message
    request_id = message.get("id")

    # A message without a method is a response to a server request; we never
    # send any, so just ignore it.
    if method is None:
        return (
            None
            if not has_id
            else _error(request_id, INVALID_REQUEST, "Missing method.")
        )
    if not isinstance(method, str):
        return _error(request_id, INVALID_REQUEST, "Method must be a string.")

    params = message.get("params") or {}
    if not isinstance(params, dict):
        return _error(request_id, INVALID_PARAMS, "params must be an object.")

    # Notifications (no id) never get a response, even for unknown methods.
    if not has_id:
        return None

    try:
        if method == "initialize":
            return _result(request_id, _initialize(params))
        if method == "ping":
            return _result(request_id, {})
        if method == "tools/list":
            return _result(request_id, {"tools": tools.list_tools()})
        if method == "tools/call":
            return _call_tool(request_id, params, user)
    except Exception:  # pragma: no cover - defensive
        logger.exception("MCP request failed: %s", method)
        return _error(request_id, INTERNAL_ERROR, "Internal error.")

    return _error(request_id, METHOD_NOT_FOUND, f"Method not found: {method}")


def _initialize(params: dict) -> dict:
    requested = params.get("protocolVersion")
    version = (
        requested
        if requested in SUPPORTED_PROTOCOL_VERSIONS
        else SUPPORTED_PROTOCOL_VERSIONS[0]
    )
    return {
        "protocolVersion": version,
        "capabilities": {"tools": {"listChanged": False}},
        "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
        "instructions": INSTRUCTIONS,
    }


def _call_tool(request_id: Any, params: dict, user) -> dict:
    name = params.get("name")
    arguments = params.get("arguments") or {}
    tool = tools.get_tool(name) if isinstance(name, str) else None
    if tool is None:
        return _error(request_id, INVALID_PARAMS, f"Unknown tool: {name}")
    if not isinstance(arguments, dict):
        return _error(request_id, INVALID_PARAMS, "arguments must be an object.")

    try:
        data = tool.run(arguments, user)
    except tools.ToolInputError as exc:
        return _result(request_id, _tool_content({"error": str(exc)}, is_error=True))
    except Exception:
        logger.exception("MCP tool %s failed", name)
        return _result(
            request_id,
            _tool_content({"error": "The tool failed unexpectedly."}, is_error=True),
        )
    return _result(request_id, _tool_content(data))


def _tool_content(data: dict, is_error: bool = False) -> dict:
    return {
        "content": [
            {
                "type": "text",
                "text": json.dumps(data, default=str, separators=(",", ":")),
            }
        ],
        "structuredContent": json.loads(json.dumps(data, default=str)),
        "isError": is_error,
    }

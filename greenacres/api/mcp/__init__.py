"""Read-only MCP (Model Context Protocol) server for CrossCut.

A small JSON-RPC 2.0 endpoint (MCP "Streamable HTTP" transport, JSON responses
only) that lets an AI assistant look at recent truck loads, sheds and extra
load items, and get stock-shed ordering recommendations. Nothing here writes
to the database.
"""

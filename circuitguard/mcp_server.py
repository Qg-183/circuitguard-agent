"""Lightweight JSON-RPC 2.0 stdio MCP Server exposing CircuitGuard as a reusable AI Agent tool."""

from __future__ import annotations

import json
import sys
from typing import Any

from circuitguard.orchestrator import CircuitGuardOrchestrator

TOOLS_SPEC = [
    {
        "name": "review_schematic",
        "description": "Review a JLCEDA Pro .eprj3 project or schematic JSON with R01-R20 deterministic rules and optional LLM semantic review.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Path to .eprj3 project or schematic.json"},
                "enable_llm": {"type": "boolean", "default": False},
                "model": {"type": "string", "description": "Optional model key from models.yaml"},
            },
            "required": ["target"],
        },
    },
    {
        "name": "fix_schematic",
        "description": "Transactionally fix detected schematic issues with snapshot backup, re-verification, and automatic rollback.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Path to .eprj3 project or schematic.json"},
                "dry_run": {"type": "boolean", "default": True},
                "enable_llm": {"type": "boolean", "default": False},
            },
            "required": ["target"],
        },
    },
    {
        "name": "list_rules",
        "description": "List all 21 built-in deterministic electrical safety rules (R01-R21).",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "whatif_analysis",
        "description": "Run What-If voltage stress propagation (e.g. changing 5V to 24V) and return newly triggered failures.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string"},
                "overrides": {"type": "object", "description": "Map of net name to voltage, e.g. {'5V': 24}"},
            },
            "required": ["target", "overrides"],
        },
    },
]


def handle_mcp_request(req: dict[str, Any]) -> dict[str, Any]:
    """Handle one JSON-RPC 2.0 MCP message and return the JSON-RPC response dict."""
    req_id = req.get("id")
    method = req.get("method", "")
    params = req.get("params") or {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "serverInfo": {"name": "circuitguard-mcp", "version": "0.1.0"},
                "capabilities": {"tools": {}},
            },
        }
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS_SPEC}}

    if method == "tools/call":
        name = params.get("name", "")
        args = params.get("arguments") or {}
        try:
            if name == "list_rules":
                content = [f"R{i:02d}" for i in range(1, 22)]
                return _ok(req_id, {"rules": content, "count": 21})
            if name == "whatif_analysis":
                from circuitguard.review.whatif import run_whatif_analysis

                rep = run_whatif_analysis(args["target"], args.get("overrides") or {})
                return _ok(req_id, rep.model_dump())
            if name == "review_schematic":
                orch = CircuitGuardOrchestrator(model_key=args.get("model"))
                s = orch.run(args["target"], auto_fix=False, dry_run=True, enable_llm=bool(args.get("enable_llm", False)))
                return _ok(req_id, s.model_dump())
            if name == "fix_schematic":
                orch = CircuitGuardOrchestrator()
                dry = bool(args.get("dry_run", True))
                s = orch.run(args["target"], auto_fix=True, dry_run=dry, enable_llm=bool(args.get("enable_llm", False)))
                return _ok(req_id, s.model_dump())
            return _err(req_id, -32601, f"Unknown tool: {name}")
        except Exception as exc:  # noqa: BLE001
            return _err(req_id, -32000, str(exc))

    return _err(req_id, -32601, f"Unknown method: {method}")


def _ok(req_id: Any, payload: Any) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "result": {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}]},
    }


def _err(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def run_stdio_server() -> None:
    """Serve MCP JSON-RPC requests line-by-line over stdin/stdout."""
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            continue
        if "id" not in req:
            continue  # notification
        resp = handle_mcp_request(req)
        sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
        sys.stdout.flush()

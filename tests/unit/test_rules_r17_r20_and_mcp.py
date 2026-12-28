"""Unit tests for R17-R20 hardware rules, stdio MCP server, and Web /api/models + Before/After SVG."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from circuitguard.graph.extractor import build_graph_from_raw
from circuitguard.mcp_server import handle_mcp_request
from circuitguard.review.rules import RuleEngine
from circuitguard.web.app import app as web_app


def test_r17_uart_tx_tx_and_r20_zero_ohm_short():
    raw = {
        "project": {"name": "r17_r20"},
        "schematics": [
            {
                "name": "S1",
                "pages": [
                    {
                        "name": "P1",
                        "components": [
                            {"primitiveId": "u1", "designator": "U1", "mpn": "ESP32-C3", "pins": [{"number": "1", "name": "TX", "net": "UART_A"}]},
                            {"primitiveId": "u2", "designator": "U2", "mpn": "CH340C", "pins": [{"number": "2", "name": "TXD", "net": "UART_A"}]},
                            {"primitiveId": "r0", "designator": "R0", "value": "0R", "pins": [{"number": "1", "name": "1", "net": "5V"}, {"number": "2", "name": "2", "net": "GND"}]},
                        ],
                    }
                ],
            }
        ],
    }
    graph = build_graph_from_raw(raw)
    rids = {f.rule_id for f in RuleEngine().run_all(graph)}
    assert "R17" in rids
    assert "R20" in rids


def test_r18_regulator_bulk_cap_and_r19_single_pin_net():
    raw = {
        "project": {"name": "r18_r19"},
        "schematics": [
            {
                "name": "S1",
                "pages": [
                    {
                        "name": "P1",
                        "components": [
                            {
                                "primitiveId": "u1",
                                "designator": "U1",
                                "mpn": "AMS1117-3.3",
                                "pins": [
                                    {"number": "1", "name": "GND", "net": "GND"},
                                    {"number": "2", "name": "VOUT", "net": "3V3"},
                                    {"number": "3", "name": "VIN", "net": "5V"},
                                ],
                            },
                            {
                                "primitiveId": "u2",
                                "designator": "U2",
                                "mpn": "SHT30",
                                "pins": [
                                    {"number": "1", "name": "VDD", "net": "3V3"},
                                    {"number": "2", "name": "GND", "net": "GND"},
                                    {"number": "3", "name": "ALERT", "net": "SENSOR_ALERT_TYPO"},
                                ],
                            },
                        ],
                    }
                ],
            }
        ],
    }
    graph = build_graph_from_raw(raw)
    rids = {f.rule_id for f in RuleEngine().run_all(graph)}
    assert "R18" in rids
    assert "R19" in rids


def test_mcp_server_initialize_list_and_call():
    init = handle_mcp_request({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert init["result"]["serverInfo"]["name"] == "circuitguard-mcp"

    listed = handle_mcp_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    names = {t["name"] for t in listed["result"]["tools"]}
    assert {"review_schematic", "fix_schematic", "list_rules", "whatif_analysis"} == names

    rules_res = handle_mcp_request(
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "list_rules", "arguments": {}}}
    )
    rules_payload = json.loads(rules_res["result"]["content"][0]["text"])
    assert rules_payload["count"] == 21

    rev_res = handle_mcp_request(
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "review_schematic",
                "arguments": {"target": "cases/case1_power_buck_charger/schematic.json", "enable_llm": False},
            },
        }
    )
    rev_payload = json.loads(rev_res["result"]["content"][0]["text"])
    assert len(rev_payload["findings"]) >= 3


def test_web_api_models_and_before_after_svg():
    client = TestClient(web_app)
    mres = client.get("/api/models").json()
    assert len(mres["models"]) >= 6

    run = client.post(
        "/api/run",
        json={"target": "cases/case1_power_buck_charger/schematic.json", "auto_fix": True, "enable_llm": False},
    ).json()
    assert "<svg " in run["topology_svg"]
    assert "<svg " in run["after_topology_svg"]

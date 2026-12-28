"""Unit tests for topological power-tree voltage propagation, R21 LDO thermal check, and What-If engine."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from circuitguard.graph.extractor import build_graph_from_raw
from circuitguard.mcp_server import handle_mcp_request
from circuitguard.review.rules import RuleEngine
from circuitguard.review.whatif import run_whatif_analysis
from circuitguard.web.app import app as web_app


def test_topological_voltage_propagation_on_unnamed_nets():
    """Nets named V_BUCK_OUT / V_LDO_OUT (no voltage in name) must get voltages via topological propagation."""
    raw = {
        "project": {"name": "topo_prop"},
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
                                "mpn": "MP1584EN",
                                "pins": [
                                    {"number": "1", "name": "VIN", "net": "12V"},
                                    {"number": "2", "name": "FB", "net": "FB1"},
                                    {"number": "3", "name": "EN", "net": "12V"},
                                    {"number": "4", "name": "GND", "net": "GND"},
                                ],
                            },
                            # R1=52.5k, R2=10k -> Vout = 0.8 * (1 + 5.25) = 5.0V on generic net "V_BUCK_OUT"
                            {
                                "primitiveId": "r1",
                                "designator": "R1",
                                "value": "52.5k",
                                "pins": [
                                    {"number": "1", "name": "1", "net": "V_BUCK_OUT"},
                                    {"number": "2", "name": "2", "net": "FB1"},
                                ],
                            },
                            {
                                "primitiveId": "r2",
                                "designator": "R2",
                                "value": "10k",
                                "pins": [
                                    {"number": "1", "name": "1", "net": "FB1"},
                                    {"number": "2", "name": "2", "net": "GND"},
                                ],
                            },
                            # 6.3V cap on V_BUCK_OUT (propagated 5.0V -> needs >= 7.5V -> triggers R01!)
                            {
                                "primitiveId": "c1",
                                "designator": "C1",
                                "value": "10uF 6.3V",
                                "pins": [
                                    {"number": "1", "name": "1", "net": "V_BUCK_OUT"},
                                    {"number": "2", "name": "2", "net": "GND"},
                                ],
                            },
                            # LDO AMS1117-3.3 fed by 12V -> propagates 3.3V onto generic net "V_CORE" AND triggers R21 thermal!
                            {
                                "primitiveId": "u2",
                                "designator": "U2",
                                "mpn": "AMS1117-3.3",
                                "pins": [
                                    {"number": "3", "name": "VIN", "net": "12V"},
                                    {"number": "2", "name": "VOUT", "net": "V_CORE"},
                                    {"number": "1", "name": "GND", "net": "GND"},
                                ],
                            },
                        ],
                    }
                ],
            }
        ],
    }
    graph = build_graph_from_raw(raw)
    assert graph.net_voltage("V_BUCK_OUT") == 5.0
    assert graph.net_voltage("V_CORE") == 3.3
    rids = {f.rule_id for f in RuleEngine().run_all(graph)}
    assert "R01" in rids  # C1 caught purely via propagated voltage!
    assert "R21" in rids  # AMS1117 (12V->3.3V @ 0.5A = 4.35W, Tj=329°C) caught!


def test_whatif_stress_analysis_on_real_clean_eprj3_and_web_mcp():
    # Baseline eprj3_real_clean has 0 findings at 5V; raising 5V -> 24V must trigger R01 (25V cap < 36V) & R02 (5.1k 0402)!
    rep = run_whatif_analysis("cases/eprj3_real_clean/cg-real-clean.eprj3", {"5V": 24.0})
    assert rep.baseline_count == 0
    assert rep.stress_count >= 2
    new_rids = {f.rule_id for f in rep.new_findings}
    assert {"R01", "R02"}.issubset(new_rids)

    # Test Web /api/whatif endpoint
    client = TestClient(web_app)
    r = client.post(
        "/api/whatif",
        json={"target": "cases/eprj3_real_clean/cg-real-clean.eprj3", "overrides": {"5V": 24.0}},
    )
    assert r.status_code == 200
    assert len(r.json()["new_findings"]) >= 2

    # Test MCP whatif_analysis tool
    mres = handle_mcp_request(
        {
            "jsonrpc": "2.0",
            "id": 9,
            "method": "tools/call",
            "params": {
                "name": "whatif_analysis",
                "arguments": {"target": "cases/eprj3_real_clean/cg-real-clean.eprj3", "overrides": {"5V": 24.0}},
            },
        }
    )
    mpayload = json.loads(mres["result"]["content"][0]["text"])
    assert len(mpayload["new_findings"]) >= 2

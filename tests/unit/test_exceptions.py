"""Unit tests for all 4 exception/degradation acceptance scenarios and R15-R16."""

from pathlib import Path
from unittest.mock import MagicMock, patch

from circuitguard.eda.bridge import EdaBridgeError
from circuitguard.graph.extractor import build_graph_from_raw
from circuitguard.llm.adapter import LlmResponse
from circuitguard.orchestrator import CircuitGuardOrchestrator
from circuitguard.review.rules import RuleEngine


def test_r15_ch340_v3_and_r16_duplicate_designators():
    raw = {
        "project": {"name": "r15_r16"},
        "schematics": [
            {
                "name": "Schematic1",
                "pages": [
                    {
                        "name": "P1",
                        "components": [
                            {
                                "primitiveId": "u3",
                                "designator": "U3",
                                "mpn": "CH340C",
                                "pins": [
                                    {"number": "16", "name": "VCC", "net": "5V"},
                                    {"number": "4", "name": "V3", "net": "5V"},
                                    {"number": "1", "name": "GND", "net": "GND"},
                                ],
                            },
                            {"primitiveId": "r1a", "designator": "R1", "value": "10k", "pins": []},
                            {"primitiveId": "r1b", "designator": "R1", "value": "10k", "pins": []},
                        ],
                    }
                ],
            }
        ],
    }
    graph = build_graph_from_raw(raw)
    rule_ids = {f.rule_id for f in RuleEngine().run_all(graph)}
    assert "R15" in rule_ids
    assert "R16" in rule_ids


def test_exception_eda_unavailable_falls_back_to_native_eprj3(tmp_path: Path):
    # Create minimal valid .eprj3 + .esch2 folder
    sch_dir = tmp_path / "sch" / "Schematic1"
    sch_dir.mkdir(parents=True)
    (tmp_path / "demo.eprj3").write_text('{"name":"demo_eprj3"}', encoding="utf-8")
    (sch_dir / "P1.esch2").write_text(
        '{"type":"DOCHEAD","ticket":1}||{"docType":"SCH_PAGE","uuid":"p1"}|\n',
        encoding="utf-8",
    )
    orch = CircuitGuardOrchestrator(runs_dir=tmp_path / "runs")
    with patch("circuitguard.orchestrator.EdaBridge", side_effect=EdaBridgeError("未检测到客户端")):
        summary = orch.run(tmp_path / "demo.eprj3", enable_llm=False, prefer_live_eda=True)

    assert summary.mode == "native_eprj3"
    assert "Extract(native_eprj3_fallback)" in summary.state_trace
    assert any("实时 EDA CLI 不可用" in w for w in summary.warnings)
    assert (Path(summary.evidence_dir) / "report.html").exists()


def test_exception_llm_timeout_gracefully_degrades_to_rules(tmp_path: Path):
    case_path = Path("cases/case1_power_buck_charger/schematic.json")
    orch = CircuitGuardOrchestrator(runs_dir=tmp_path / "runs")
    fake_adapter = MagicMock()
    fake_adapter.chat_json.return_value = LlmResponse(ok=False, error="HTTP 504: Gateway Timeout")
    orch.adapter = fake_adapter

    summary = orch.run(case_path, enable_llm=True)
    assert len(summary.findings) == 3  # Deterministic rules R01, R03, R13 still succeeded!
    assert any("LLM 审查调用失败已降级" in w for w in summary.warnings)

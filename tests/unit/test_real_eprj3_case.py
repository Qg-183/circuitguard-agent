"""End-to-end tests on all 3 real JLCEDA Pro .eprj3 test projects in cases/."""

import shutil
from pathlib import Path
from unittest.mock import patch

from circuitguard.eda.bridge import EdaBridgeError
from circuitguard.graph.eprj3_parser import load_graph_from_eprj3
from circuitguard.orchestrator import CircuitGuardOrchestrator
from circuitguard.review.rules import RuleEngine


def test_real_eprj3_power_case_review_and_full_zero_remaining_fix(tmp_path: Path):
    src_dir = Path("cases/eprj3_real_power")
    work_dir = tmp_path / "eprj3_real_power"
    shutil.copytree(src_dir, work_dir)
    proj_file = work_dir / "cg-real-power.eprj3"

    graph = load_graph_from_eprj3(proj_file)
    assert {"C1", "R1", "C2"}.issubset({c.designator for c in graph.components})
    findings = RuleEngine().run_all(graph)
    assert {"R01", "R02"}.issubset({f.rule_id for f in findings})
    assert all(f.location.designator != "C2" for f in findings)

    orch = CircuitGuardOrchestrator(runs_dir=tmp_path / "runs")
    with patch("circuitguard.orchestrator.EdaBridge", side_effect=EdaBridgeError("offline-test")):
        summary = orch.run(proj_file, auto_fix=True, dry_run=False, enable_llm=False)

    assert summary.mode == "native_eprj3"
    assert summary.fix_report is not None
    assert summary.fix_report.rolled_back is False
    # Both R01 (cap voltage) and R02 (resistor power) are auto-fixed -> 0 remaining!
    assert summary.fix_report.before_findings == 2
    assert summary.fix_report.after_findings == 0


def test_real_eprj3_led_cap_and_clean_control(tmp_path: Path):
    # Case 2: LED1 (R11) + C1 6.3V on 5V (R01)
    g_led = load_graph_from_eprj3("cases/eprj3_real_led_cap/cg-real-led-cap.eprj3")
    rids = {f.rule_id for f in RuleEngine().run_all(g_led)}
    assert {"R01", "R11"}.issubset(rids)

    # Case 3: Clean real .eprj3 -> 0 false positives!
    g_clean = load_graph_from_eprj3("cases/eprj3_real_clean/cg-real-clean.eprj3")
    assert RuleEngine().run_all(g_clean) == []

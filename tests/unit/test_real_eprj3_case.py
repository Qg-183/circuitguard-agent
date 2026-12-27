"""End-to-end test on the real JLCEDA Pro .eprj3 test project (cases/eprj3_real_power)."""

import shutil
from pathlib import Path
from unittest.mock import patch

from circuitguard.eda.bridge import EdaBridgeError
from circuitguard.graph.eprj3_parser import load_graph_from_eprj3
from circuitguard.orchestrator import CircuitGuardOrchestrator
from circuitguard.review.rules import RuleEngine


def test_real_eprj3_power_case_review_and_transactional_fix(tmp_path: Path):
    src_dir = Path("cases/eprj3_real_power")
    assert (src_dir / "cg-real-power.eprj3").exists()

    # Work on an isolated copy so the repo fixture stays intact
    work_dir = tmp_path / "eprj3_real_power"
    shutil.copytree(src_dir, work_dir)
    proj_file = work_dir / "cg-real-power.eprj3"

    # 1. Verify native .eprj3 parsing extracts C1, R1, C2 and 12V/5V/GND nets
    graph = load_graph_from_eprj3(proj_file)
    des_set = {c.designator for c in graph.components}
    assert {"C1", "R1", "C2"}.issubset(des_set)
    assert graph.net_voltage("12V") == 12.0
    assert graph.net_voltage("5V") == 5.0
    assert graph.net_voltage("GND") == 0.0

    # 2. Verify R01 (C1 6.3V on 12V) and R02 (R1 100R 0402 on 12V) detected, C2 clean
    findings = RuleEngine().run_all(graph)
    rule_ids = {f.rule_id for f in findings}
    assert {"R01", "R02"}.issubset(rule_ids)
    assert all(f.location.designator != "C2" for f in findings)

    # 3. Verify transactional native .eprj3 fix resolves R01 on disk without rollback
    orch = CircuitGuardOrchestrator(runs_dir=tmp_path / "runs")
    with patch("circuitguard.orchestrator.EdaBridge", side_effect=EdaBridgeError("offline-test")):
        summary = orch.run(proj_file, auto_fix=True, dry_run=False, enable_llm=False)

    assert summary.mode == "native_eprj3"
    assert summary.fix_report is not None
    assert summary.fix_report.rolled_back is False
    assert summary.fix_report.after_findings < summary.fix_report.before_findings

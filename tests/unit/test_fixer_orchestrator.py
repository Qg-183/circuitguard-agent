"""Unit tests for transactional Fixer and Orchestrator end-to-end closed loop."""

import json
from pathlib import Path

from circuitguard.orchestrator import CircuitGuardOrchestrator


def test_orchestrator_offline_review_fix_reverify(tmp_path: Path):
    fixture = {
        "project": {"uuid": "p_fix", "name": "fix_demo"},
        "schematics": [
            {
                "name": "Schematic1",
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
                                    {"number": "2", "name": "FB", "net": "FB"},
                                    {"number": "3", "name": "EN", "net": "12V"},
                                    {"number": "4", "name": "GND", "net": "GND"},
                                ],
                            },
                            {
                                "primitiveId": "r1",
                                "designator": "R1",
                                "value": "35k",
                                "pins": [
                                    {"number": "1", "name": "1", "net": "3V3"},
                                    {"number": "2", "name": "2", "net": "FB"},
                                ],
                            },
                            {
                                "primitiveId": "r2",
                                "designator": "R2",
                                "value": "10k",
                                "pins": [
                                    {"number": "1", "name": "1", "net": "FB"},
                                    {"number": "2", "name": "2", "net": "GND"},
                                ],
                            },
                            {
                                "primitiveId": "c1",
                                "designator": "C1",
                                "value": "10uF 6.3V",
                                "pins": [
                                    {"number": "1", "name": "1", "net": "12V"},
                                    {"number": "2", "name": "2", "net": "GND"},
                                ],
                            },
                        ],
                    }
                ],
            }
        ],
    }
    case_file = tmp_path / "case.json"
    case_file.write_text(json.dumps(fixture), encoding="utf-8")

    orch = CircuitGuardOrchestrator(runs_dir=tmp_path / "runs")
    summary = orch.run(case_file, auto_fix=True, dry_run=False, enable_llm=False)

    assert len(summary.findings) == 2  # R01 + R03
    assert summary.fix_report is not None
    assert summary.fix_report.rolled_back is False
    assert summary.fix_report.before_findings == 2
    assert summary.fix_report.after_findings == 0  # Both resolved!
    assert Path(summary.report_path).exists()

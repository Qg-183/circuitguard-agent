"""Unit tests for CLI commands, Web API (incl. CSV export), Benchmark, T-junctions, custom_rules, and rollback."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from typer.testing import CliRunner

from circuitguard.bench.runner import run_benchmark
from circuitguard.cli import app as cli_app
from circuitguard.fix.executor import apply_patches_offline
from circuitguard.graph.eprj3_parser import load_graph_from_eprj3
from circuitguard.graph.extractor import build_graph_from_raw
from circuitguard.review.rules import RuleEngine
from circuitguard.web.app import app as web_app


def test_cli_rules_review_and_fix_commands(tmp_path: Path):
    runner = CliRunner()
    r_rules = runner.invoke(cli_app, ["rules"])
    assert r_rules.exit_code == 0
    assert "R01" in r_rules.output and "R16" in r_rules.output

    r_rev = runner.invoke(cli_app, ["review", "cases/case1_power_buck_charger/schematic.json", "--no-llm"])
    assert r_rev.exit_code == 0
    assert "R01" in r_rev.output and "R03" in r_rev.output

    r_fix = runner.invoke(cli_app, ["fix", "cases/case1_power_buck_charger/schematic.json", "--auto", "--no-llm"])
    assert r_fix.exit_code == 0
    assert "-> 0" in r_fix.output


def test_web_dashboard_api_and_csv_export():
    client = TestClient(web_app)
    assert client.get("/").status_code == 200

    cases = client.get("/api/cases").json()
    assert len(cases) >= 7  # 3 real .eprj3 + 4 JSON

    run_resp = client.post(
        "/api/run",
        json={"target": "cases/case1_power_buck_charger/schematic.json", "auto_fix": True, "enable_llm": False},
    )
    assert run_resp.status_code == 200
    data = run_resp.json()
    assert data["fix_report"]["after_findings"] == 0
    assert data["stats"]["components"] == 6

    # Verify HTML & CSV export endpoints
    html_r = client.get(data["html_report_url"])
    assert html_r.status_code == 200 and "CircuitGuard" in html_r.text

    csv_r = client.get(data["csv_report_url"])
    assert csv_r.status_code == 200
    assert "R01" in csv_r.text and "R03" in csv_r.text

    runs = client.get("/api/runs").json()
    assert len(runs) >= 1


def test_benchmark_runner_baseline_only(tmp_path: Path):
    out_md = tmp_path / "report.md"
    # Run baseline-only on case0 + case1 subset for fast deterministic unit verification
    subset = tmp_path / "cases"
    for name in ("case0_clean_control", "case1_power_buck_charger"):
        dst = subset / name
        dst.mkdir(parents=True)
        for fname in ("schematic.json", "expected.json"):
            (dst / fname).write_text((Path("cases") / name / fname).read_text(encoding="utf-8"), encoding="utf-8")

    # Force only deterministic baseline (pass empty model_keys list -> None would pick .env models)
    with patch("circuitguard.bench.runner.load_models_config", return_value=("", {})):
        rp = run_benchmark(cases_dir=subset, model_keys=None, output_path=out_md)
    txt = rp.read_text(encoding="utf-8")
    assert "100.0% (3/3)" in txt
    assert "**PASS**" in txt


def test_eprj3_t_junction_net_detection(tmp_path: Path):
    """Vertical wire endpoint landing on midpoint of horizontal wire must union into the same net."""
    sch_dir = tmp_path / "sch" / "Schematic1"
    sch_dir.mkdir(parents=True)
    (tmp_path / "t_junc.eprj3").write_text('{"name":"t_junc"}', encoding="utf-8")
    # Horizontal wire (0,100)-(200,100) labeled 12V; vertical wire (100,100)-(100,200) unlabeled touching midpoint!
    lines = [
        '{"type":"DOCHEAD","ticket":1}||{"docType":"SYMBOL","uuid":"sym_c"}|',
        '{"type":"PIN","ticket":2,"id":"p1"}||{"x":0,"y":0}|',
        '{"type":"ATTR","ticket":3,"id":"a1"}||{"parentId":"p1","key":"Pin Number","value":"1"}|',
        '{"type":"PIN","ticket":4,"id":"p2"}||{"x":0,"y":50}|',
        '{"type":"ATTR","ticket":5,"id":"a2"}||{"parentId":"p2","key":"Pin Number","value":"2"}|',
        '{"type":"DOCHEAD","ticket":10}||{"docType":"SCH_PAGE","uuid":"pg1"}|',
        '{"type":"LINE","ticket":11,"id":"l1"}||{"startX":0,"startY":100,"endX":200,"endY":100,"lineGroup":"w1"}|',
        '{"type":"ATTR","ticket":12,"id":"aw1"}||{"parentId":"w1","key":"NET","value":"12V"}|',
        '{"type":"LINE","ticket":13,"id":"l2"}||{"startX":100,"startY":100,"endX":100,"endY":200,"lineGroup":"w2"}|',
        '{"type":"LINE","ticket":14,"id":"l3"}||{"startX":100,"startY":250,"endX":200,"endY":250,"lineGroup":"w3"}|',
        '{"type":"ATTR","ticket":15,"id":"aw3"}||{"parentId":"w3","key":"NET","value":"GND"}|',
        '{"type":"COMPONENT","ticket":16,"id":"c1"}||{"x":100,"y":200,"rotation":0,"isMirror":false}|',
        '{"type":"ATTR","ticket":17,"id":"ac1"}||{"parentId":"c1","key":"Symbol","value":"sym_c"}|',
        '{"type":"ATTR","ticket":18,"id":"ac2"}||{"parentId":"c1","key":"Designator","value":"C1"}|',
        '{"type":"ATTR","ticket":19,"id":"ac3"}||{"parentId":"c1","key":"Value","value":"10uF"}|',
        '{"type":"ATTR","ticket":20,"id":"ac4"}||{"parentId":"c1","key":"Voltage Rating","value":"6.3V"}|',
    ]
    (sch_dir / "P1.esch2").write_text("\n".join(lines) + "\n", encoding="utf-8")

    graph = load_graph_from_eprj3(tmp_path / "t_junc.eprj3")
    c1 = graph.component_map()["C1"]
    assert c1.pins[0].net == "12V"  # Connected via T-junction!
    assert c1.pins[1].net == "GND"
    findings = RuleEngine().run_all(graph)
    assert any(f.rule_id == "R01" for f in findings)


def test_custom_rules_yaml_overrides_derating_and_disables_rule(tmp_path: Path):
    cfg = tmp_path / "custom_rules.yaml"
    cfg.write_text("thresholds:\n  cap_derating_ceramic: 2.5\ndisabled_rules:\n  - R02\n", encoding="utf-8")
    raw = {
        "project": {"name": "custom_test"},
        "schematics": [
            {
                "name": "S1",
                "pages": [
                    {
                        "name": "P1",
                        "components": [
                            {
                                "primitiveId": "c1",
                                "designator": "C1",
                                "value": "10uF 10V",  # 10V on 5V: passes 1.5x (7.5V), fails 2.5x (12.5V)!
                                "pins": [
                                    {"number": "1", "name": "1", "net": "5V"},
                                    {"number": "2", "name": "2", "net": "GND"},
                                ],
                            },
                            {
                                "primitiveId": "r1",
                                "designator": "R1",
                                "value": "10R",  # would trigger R02, but R02 is disabled!
                                "pins": [
                                    {"number": "1", "name": "1", "net": "5V"},
                                    {"number": "2", "name": "2", "net": "GND"},
                                ],
                            },
                        ],
                    }
                ],
            }
        ],
    }
    graph = build_graph_from_raw(raw)
    findings = RuleEngine(rules_config_path=cfg).run_all(graph)
    rids = {f.rule_id for f in findings}
    assert "R01" in rids
    assert "R02" not in rids


def test_offline_fixer_dry_run_and_add_component():
    graph = build_graph_from_raw(json.loads(Path("cases/case2_mcu_i2c_5v/schematic.json").read_text(encoding="utf-8")))
    findings = RuleEngine().run_all(graph)
    # Dry-run must not apply patches
    _, dry_rep = apply_patches_offline(graph, findings, dry_run=True)
    assert dry_rep.dry_run is True
    assert all(not o.applied for o in dry_rep.outcomes)

    # Real offline apply adds pull-ups/decoupling caps and reduces findings
    fixed_g, real_rep = apply_patches_offline(graph, findings, dry_run=False)
    assert real_rep.rolled_back is False
    assert real_rep.after_findings < real_rep.before_findings
    assert len(fixed_g.components) > len(graph.components)

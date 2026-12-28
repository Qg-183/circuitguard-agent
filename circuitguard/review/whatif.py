"""What-If Voltage Stress & Impact Analysis engine (topological propagation + R01-R21 delta)."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from circuitguard.graph.eprj3_parser import load_graph_from_eprj3
from circuitguard.graph.extractor import load_graph_from_json_file
from circuitguard.graph.model import DesignGraph
from circuitguard.graph.power_tree import annotate_power_tree
from circuitguard.review.finding import Finding
from circuitguard.review.rules import RuleEngine


class WhatIfReport(BaseModel):
    project: str
    overrides: dict[str, float]
    baseline_count: int
    stress_count: int
    new_findings: list[Finding] = Field(default_factory=list)
    resolved_findings: list[Finding] = Field(default_factory=list)
    all_stress_findings: list[Finding] = Field(default_factory=list)
    propagated_rails: list[dict[str, Any]] = Field(default_factory=list)


def _load_any_graph(target: str | Path) -> DesignGraph:
    p = Path(target).resolve()
    if p.is_file() and p.suffix.lower() == ".json":
        return load_graph_from_json_file(p)
    return load_graph_from_eprj3(p)


def run_whatif_analysis(
    target: str | Path,
    overrides: dict[str, float],
) -> WhatIfReport:
    """Compare baseline schematic vs. voltage-override stress scenario using topological propagation."""
    base_graph = _load_any_graph(target)
    engine = RuleEngine()
    base_findings = engine.run_all(base_graph)

    stress_graph = copy.deepcopy(base_graph)
    # Clear non-override voltages so propagation recalculates cleanly
    for net in stress_graph.nets.values():
        net.voltage = None
        net.voltage_source = ""
    stress_graph = annotate_power_tree(stress_graph, voltage_overrides=overrides)
    stress_findings = RuleEngine().run_all(stress_graph)

    def _sig(f: Finding) -> tuple[str, str, str]:
        return (f.rule_id, f.location.designator, f.location.net)

    base_sigs = {_sig(f) for f in base_findings}
    stress_sigs = {_sig(f) for f in stress_findings}

    new_f = [f for f in stress_findings if _sig(f) not in base_sigs]
    res_f = [f for f in base_findings if _sig(f) not in stress_sigs]

    rails = [
        {
            "name": k,
            "voltage": v.voltage,
            "source": v.voltage_source,
            "pins": len(v.pins),
        }
        for k, v in stress_graph.nets.items()
        if v.is_power
    ]

    return WhatIfReport(
        project=str(target),
        overrides=overrides,
        baseline_count=len(base_findings),
        stress_count=len(stress_findings),
        new_findings=new_f,
        resolved_findings=res_f,
        all_stress_findings=stress_findings,
        propagated_rails=rails,
    )

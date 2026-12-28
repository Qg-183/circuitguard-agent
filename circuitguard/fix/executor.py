"""Transactional schematic patch executor with snapshot rollback and re-verification."""

from __future__ import annotations

import copy
import shutil
import tempfile
from pathlib import Path
from typing import Any, Optional

from pydantic import BaseModel, Field

from circuitguard.eda.bridge import EdaBridge
from circuitguard.graph.model import Component, DesignGraph, Net, Pin
from circuitguard.graph.power_tree import annotate_power_tree
from circuitguard.review.finding import Finding, PatchOp
from circuitguard.review.rules import RuleEngine


class PatchOutcome(BaseModel):
    finding_id: str
    action: str
    summary: str
    applied: bool
    error: str = ""


class FixReport(BaseModel):
    dry_run: bool
    rolled_back: bool = False
    rollback_reason: str = ""
    outcomes: list[PatchOutcome] = Field(default_factory=list)
    before_findings: int = 0
    after_findings: int = 0
    before_drc_violations: int = 0
    after_drc_violations: int = 0


def collect_fixable_findings(findings: list[Finding]) -> list[Finding]:
    return [f for f in findings if f.fix is not None]


def apply_patches_offline(
    graph: DesignGraph,
    findings: list[Finding],
    dry_run: bool = False,
) -> tuple[DesignGraph, FixReport]:
    """Apply fix patches to an in-memory DesignGraph copy with automatic re-verification & rollback."""
    fixable = collect_fixable_findings(findings)
    report = FixReport(
        dry_run=dry_run,
        before_findings=len(findings),
        after_findings=len(findings),
        before_drc_violations=len(graph.drc_violations),
        after_drc_violations=len(graph.drc_violations),
    )
    if dry_run or not fixable:
        for f in fixable:
            report.outcomes.append(
                PatchOutcome(
                    finding_id=f.id,
                    action=f.fix.action,  # type: ignore[union-attr]
                    summary=f.fix.summary,  # type: ignore[union-attr]
                    applied=False,
                    error="dry-run preview",
                )
            )
        return graph, report

    snapshot = copy.deepcopy(graph)
    working = copy.deepcopy(graph)
    cmap = working.component_map()
    added_idx = 900

    for f in fixable:
        patch: PatchOp = f.fix  # type: ignore[assignment]
        try:
            if patch.action == "update_value":
                des = patch.target.get("designator", "")
                comp = cmap.get(des)
                if not comp:
                    raise ValueError(f"未找到器件 {des}")
                props = patch.payload.get("properties") or {}
                if "Value" in props:
                    comp.value = str(props["Value"])
                comp.properties.update(props)
                report.outcomes.append(
                    PatchOutcome(finding_id=f.id, action=patch.action, summary=patch.summary, applied=True)
                )
            elif patch.action == "add_component":
                added_idx += 1
                ctype = patch.payload.get("type", "resistor")
                prefix = "R" if ctype == "resistor" else "C"
                des = f"{prefix}{added_idx}"
                net_a = patch.payload.get("net_a") or patch.target.get("net") or f"{des}_A"
                net_b = patch.payload.get("net_b") or "3V3"
                # If fixing a floating pin (R08), connect pin to a pull-up net
                if "pin" in patch.payload and patch.target.get("designator"):
                    target_comp = cmap.get(patch.target["designator"])
                    if target_comp:
                        for p in target_comp.pins:
                            if p.name == patch.payload["pin"] or p.number == str(patch.target.get("pin")):
                                net_a = p.net or f"{target_comp.designator}_{p.name}"
                                p.net = net_a
                                n_obj = working.nets.setdefault(net_a, Net(name=net_a))
                                n_obj.pins.append((target_comp.designator, p.number, p.name))
                                break
                new_comp = Component(
                    primitive_id=f"auto_{des}",
                    designator=des,
                    value=str(patch.payload.get("value", "10k")),
                    pins=[
                        Pin(number="1", name="1", net=net_a),
                        Pin(number="2", name="2", net=net_b),
                    ],
                )
                working.components.append(new_comp)
                cmap[des] = new_comp
                for pin in new_comp.pins:
                    if pin.net:
                        n_obj = working.nets.setdefault(pin.net, Net(name=pin.net))
                        n_obj.pins.append((des, pin.number, pin.name))
                report.outcomes.append(
                    PatchOutcome(finding_id=f.id, action=patch.action, summary=patch.summary, applied=True)
                )
            elif patch.action == "set_no_connect":
                des = patch.target.get("designator", "")
                pnum = str(patch.target.get("pinNumber", ""))
                comp = cmap.get(des)
                if not comp:
                    raise ValueError(f"未找到器件 {des}")
                for p in comp.pins:
                    if p.number == pnum:
                        p.no_connect = True
                report.outcomes.append(
                    PatchOutcome(finding_id=f.id, action=patch.action, summary=patch.summary, applied=True)
                )
            else:
                report.outcomes.append(
                    PatchOutcome(
                        finding_id=f.id,
                        action=patch.action,
                        summary=patch.summary,
                        applied=False,
                        error=f"暂不支持离线模拟动作 {patch.action}",
                    )
                )
        except Exception as exc:  # noqa: BLE001
            report.outcomes.append(
                PatchOutcome(finding_id=f.id, action=patch.action, summary=patch.summary, applied=False, error=str(exc))
            )

    working = annotate_power_tree(working)
    after_findings = RuleEngine().run_all(working)
    report.after_findings = len(after_findings)

    # Rollback if fix somehow worsened the finding count
    if report.after_findings > report.before_findings:
        report.rolled_back = True
        report.rollback_reason = f"复验问题数上升 ({report.before_findings} -> {report.after_findings})，已自动回滚"
        report.after_findings = report.before_findings
        return snapshot, report

    return working, report


def apply_patches_live(
    bridge: EdaBridge,
    session_id: str,
    graph: DesignGraph,
    findings: list[Finding],
    project_dir: Path,
    dry_run: bool = False,
) -> FixReport:
    """Apply patches directly to a live JLCEDA Pro project with filesystem snapshot rollback."""
    fixable = collect_fixable_findings(findings)
    report = FixReport(
        dry_run=dry_run,
        before_findings=len(findings),
        after_findings=len(findings),
        before_drc_violations=len(graph.drc_violations),
        after_drc_violations=len(graph.drc_violations),
    )
    if dry_run or not fixable:
        for f in fixable:
            report.outcomes.append(
                PatchOutcome(
                    finding_id=f.id,
                    action=f.fix.action,  # type: ignore[union-attr]
                    summary=f.fix.summary,  # type: ignore[union-attr]
                    applied=False,
                    error="dry-run preview",
                )
            )
        return report

    backup_root = Path(tempfile.mkdtemp(prefix=".cg_backup_", dir=str(project_dir.parent)))
    backup_proj = backup_root / project_dir.name
    shutil.copytree(project_dir, backup_proj)

    try:
        for idx, f in enumerate(fixable, start=1):
            patch = f.fix
            assert patch is not None
            if patch.action not in {"update_value", "set_no_connect", "add_net_label", "add_component"}:
                report.outcomes.append(
                    PatchOutcome(
                        finding_id=f.id,
                        action=patch.action,
                        summary=patch.summary,
                        applied=False,
                        error=f"实时模式暂不支持动作 {patch.action}",
                    )
                )
                continue

            payload = dict(patch.payload)
            if patch.action == "add_component":
                payload.setdefault("x", 600)
                payload.setdefault("y", 180 + idx * 80)
                prefix = "C" if payload.get("type") == "capacitor" else "R"
                payload.setdefault("designator", f"{prefix}{900 + idx}")

            args_obj: dict[str, Any] = {
                "projectId": graph.project_id,
                "schematicName": f.location.schematic_name,
                "pageName": f.location.page_name,
                "action": patch.action,
                "target": patch.target,
                "payload": payload,
            }
            resp = bridge.invoke_template(session_id, "apply_patch.js", args_obj=args_obj)
            val = resp.value if isinstance(resp.value, dict) else {}
            if val.get("applied"):
                report.outcomes.append(
                    PatchOutcome(finding_id=f.id, action=patch.action, summary=patch.summary, applied=True)
                )
            else:
                report.outcomes.append(
                    PatchOutcome(
                        finding_id=f.id,
                        action=patch.action,
                        summary=patch.summary,
                        applied=False,
                        error=str(val.get("error") or "source api returned applied=false"),
                    )
                )

        # Re-verify DRC
        drc_resp = bridge.invoke_template(session_id, "run_drc.js")
        drc_val = drc_resp.value if isinstance(drc_resp.value, dict) else {}
        report.after_drc_violations = int(drc_val.get("violationCount") or 0)
        if report.after_drc_violations > report.before_drc_violations:
            shutil.rmtree(project_dir)
            shutil.copytree(backup_proj, project_dir)
            report.rolled_back = True
            report.rollback_reason = (
                f"修复后 DRC 违例增加 ({report.before_drc_violations} -> {report.after_drc_violations})，已回滚快照"
            )
    except Exception as exc:  # noqa: BLE001
        if backup_proj.exists():
            shutil.rmtree(project_dir, ignore_errors=True)
            shutil.copytree(backup_proj, project_dir)
        report.rolled_back = True
        report.rollback_reason = f"实时修复异常已回滚: {exc}"
    finally:
        shutil.rmtree(backup_root, ignore_errors=True)

    return report

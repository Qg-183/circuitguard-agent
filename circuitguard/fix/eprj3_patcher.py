"""Transactional native .eprj3/.esch2 patcher gated by `lceda-pro format validate`."""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path
from typing import Any, Optional

from circuitguard.eda.bridge import EdaBridge, EdaBridgeError
from circuitguard.fix.executor import FixReport, PatchOutcome, collect_fixable_findings
from circuitguard.graph.eprj3_parser import load_graph_from_eprj3
from circuitguard.graph.model import DesignGraph
from circuitguard.review.finding import Finding
from circuitguard.review.rules import RuleEngine


def _patch_esch2_component_attrs(
    esch2_path: Path,
    component_id: str,
    updates: dict[str, str],
) -> bool:
    """Surgically update ATTR values for a given COMPONENT primitive_id inside an .esch2 file."""
    lines = esch2_path.read_text(encoding="utf-8", errors="replace").splitlines()
    out_lines: list[str] = []
    in_sch_page = False
    modified = False

    # Map normalized patch property keys to JLCEDA .esch2 ATTR keys
    key_aliases: dict[str, set[str]] = {
        "Value": {"Value", "Resistance", "Capacitance"},
        "Voltage": {"Voltage Rating", "Voltage-Supply(Max)", "Voltage"},
    }
    target_keys: dict[str, str] = {}
    for k, v in updates.items():
        if k in key_aliases:
            for alias in key_aliases[k]:
                target_keys[alias] = str(v)
        else:
            target_keys[k] = str(v)

    for line in lines:
        stripped = line.strip()
        if "||" not in stripped:
            out_lines.append(line)
            continue
        h_str, b_str = stripped.split("||", 1)
        has_trailing_pipe = b_str.endswith("|")
        b_core = b_str[:-1] if has_trailing_pipe else b_str
        try:
            h = json.loads(h_str)
            b = json.loads(b_core)
        except json.JSONDecodeError:
            out_lines.append(line)
            continue

        if h.get("type") == "DOCHEAD":
            in_sch_page = b.get("docType") == "SCH_PAGE"
            out_lines.append(line)
            continue

        if (
            in_sch_page
            and h.get("type") == "ATTR"
            and str(b.get("parentId") or "") == component_id
            and str(b.get("key") or "") in target_keys
        ):
            attr_key = str(b["key"])
            new_val = target_keys[attr_key]
            # If updating Value on a capacitor whose Value is "10uF" and Voltage Rating is separate, keep value clean
            if attr_key == "Value" and " " in new_val and "Voltage" in updates:
                new_val = new_val.split()[0]
            b["value"] = new_val
            rebuilt = (
                json.dumps(h, ensure_ascii=False, separators=(",", ":"))
                + "||"
                + json.dumps(b, ensure_ascii=False, separators=(",", ":"))
                + ("|" if has_trailing_pipe else "")
            )
            out_lines.append(rebuilt)
            modified = True
        else:
            out_lines.append(line)

    if modified:
        # JLCEDA protocol specifies LF line endings ("|\n")
        esch2_path.write_text("\n".join(out_lines) + "\n", encoding="utf-8", newline="\n")
    return modified


def apply_patches_eprj3(
    target_path: str | Path,
    graph: DesignGraph,
    findings: list[Finding],
    dry_run: bool = False,
    bridge: Optional[EdaBridge] = None,
) -> tuple[DesignGraph, FixReport]:
    """Transactionally patch a real .eprj3 project on disk with snapshot rollback & format validate."""
    p = Path(target_path).resolve()
    proj_dir = p.parent if p.is_file() else p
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

    backup_root = Path(tempfile.mkdtemp(prefix=".cg_eprj3_bak_", dir=str(proj_dir.parent)))
    backup_proj = backup_root / proj_dir.name
    shutil.copytree(proj_dir, backup_proj)
    touched_files: set[Path] = set()

    try:
        sch_root = proj_dir / "sch"
        esch2_files = sorted(sch_root.rglob("*.esch2")) if sch_root.exists() else sorted(proj_dir.rglob("*.esch2"))

        for f in fixable:
            patch = f.fix
            assert patch is not None
            if patch.action != "update_value":
                report.outcomes.append(
                    PatchOutcome(
                        finding_id=f.id,
                        action=patch.action,
                        summary=patch.summary,
                        applied=False,
                        error="新增器件类 Patch 需在已登录的嘉立创EDA实时会话中执行",
                    )
                )
                continue

            prim_id = str(patch.target.get("primitiveId") or f.location.primitive_id or "")
            props = {str(k): str(v) for k, v in (patch.payload.get("properties") or {}).items()}
            applied_any = False
            for ef in esch2_files:
                if _patch_esch2_component_attrs(ef, prim_id, props):
                    touched_files.add(ef)
                    applied_any = True
            report.outcomes.append(
                PatchOutcome(
                    finding_id=f.id,
                    action=patch.action,
                    summary=patch.summary,
                    applied=applied_any,
                    error="" if applied_any else f"未在 .esch2 中匹配到图元 {prim_id}",
                )
            )

        # Gate 1: Run `lceda-pro format validate --lenient` if CLI is installed
        if touched_files:
            validator = bridge
            if validator is None:
                try:
                    validator = EdaBridge()
                except EdaBridgeError:
                    validator = None
            if validator is not None:
                for ef in touched_files:
                    val_resp = validator.format_validate(ef, lenient=True)
                    val_obj = val_resp.value if isinstance(val_resp.value, dict) else {}
                    err_cnt = int((val_obj.get("summary") or {}).get("error") or 0)
                    if not val_resp.ok or err_cnt > 0:
                        raise RuntimeError(f"format validate 校验未通过 ({ef.name}: {err_cnt} errors)")

        # Gate 2: Re-parse .eprj3 and re-run RuleEngine
        new_graph = load_graph_from_eprj3(proj_dir)
        after_findings = RuleEngine().run_all(new_graph)
        report.after_findings = len(after_findings)
        if report.after_findings > report.before_findings:
            raise RuntimeError(f"复验问题数上升 ({report.before_findings} -> {report.after_findings})")

        return new_graph, report

    except Exception as exc:  # noqa: BLE001
        shutil.rmtree(proj_dir, ignore_errors=True)
        shutil.copytree(backup_proj, proj_dir)
        report.rolled_back = True
        report.rollback_reason = f"原生 .eprj3 修复校验失败已回滚: {exc}"
        report.after_findings = report.before_findings
        return graph, report
    finally:
        shutil.rmtree(backup_root, ignore_errors=True)

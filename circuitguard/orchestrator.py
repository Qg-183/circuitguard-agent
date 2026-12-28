"""Deterministic state-machine Orchestrator for CircuitGuard Agent."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from pydantic import BaseModel, Field

from circuitguard.eda.bridge import EdaBridge, EdaBridgeError
from circuitguard.fix.eprj3_patcher import apply_patches_eprj3
from circuitguard.fix.executor import FixReport, apply_patches_live, apply_patches_offline
from circuitguard.graph.eprj3_parser import load_graph_from_eprj3
from circuitguard.graph.extractor import build_graph_from_raw, load_graph_from_json_file
from circuitguard.graph.model import DesignGraph
from circuitguard.graph.svg_render import render_topology_svg
from circuitguard.knowledge.datasheet import parse_datasheet_to_spec
from circuitguard.knowledge.parts_db import PartSpec
from circuitguard.llm.adapter import ModelAdapter, load_models_config
from circuitguard.review.finding import Finding
from circuitguard.review.llm_review import run_llm_semantic_review
from circuitguard.review.rules import RuleEngine


class RunSummary(BaseModel):
    run_id: str
    mode: str  # "live_eda" | "offline_json"
    project: str
    model_used: str = "deterministic-only"
    state_trace: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    fix_report: Optional[FixReport] = None
    evidence_dir: str = ""
    report_path: str = ""


class CircuitGuardOrchestrator:
    """Coordinates Connect -> Extract -> Enrich -> Review -> Plan -> Execute -> Verify -> Report."""

    def __init__(
        self,
        model_key: Optional[str] = None,
        models_config_path: Optional[str | Path] = None,
        runs_dir: str | Path = "runs",
    ) -> None:
        self.runs_dir = Path(runs_dir)
        default_key, models = load_models_config(models_config_path)
        chosen_key = model_key or default_key
        self.model_config = models.get(chosen_key) if chosen_key else None
        self.adapter: Optional[ModelAdapter] = None
        if self.model_config and self.model_config.is_configured():
            self.adapter = ModelAdapter(self.model_config)

    def run(
        self,
        target_path: str | Path,
        *,
        auto_fix: bool = False,
        dry_run: bool = True,
        enable_llm: bool = True,
        datasheets_dir: Optional[str | Path] = None,
        prefer_live_eda: bool = False,
    ) -> RunSummary:
        target = Path(target_path).resolve()
        run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        ev_dir = self.runs_dir / f"{run_id}_{target.stem}"
        ev_dir.mkdir(parents=True, exist_ok=True)

        summary = RunSummary(
            run_id=run_id,
            mode="offline_json" if target.is_file() and target.suffix.lower() == ".json" else "live_eda",
            project=str(target),
            model_used=(
                f"{self.model_config.vendor}/{self.model_config.model}"
                if (enable_llm and self.adapter and self.model_config)
                else "deterministic-only"
            ),
            evidence_dir=str(ev_dir),
        )

        # ---- 1. Connect & Extract ----
        bridge: Optional[EdaBridge] = None
        session_id: Optional[str] = None
        graph: Optional[DesignGraph] = None

        try:
            if summary.mode == "offline_json":
                summary.state_trace.append("Extract(offline_json)")
                graph = load_graph_from_json_file(target)
            elif not prefer_live_eda:
                # High-speed native .eprj3/.esch2 path (~20-280ms vs ~11s Electron session boot)
                summary.state_trace.append("Extract(native_eprj3_fast)")
                summary.mode = "native_eprj3"
                graph = load_graph_from_eprj3(target)
            else:
                summary.state_trace.append("Connect(live_eda)")
                try:
                    bridge = EdaBridge(evidence_dir=ev_dir)
                    doc_resp = bridge.doctor()
                    if doc_resp.ok and (doc_resp.value or {}).get("connected"):
                        session_id = bridge.open_project(target)
                        summary.state_trace.append("Extract(live_eda)")
                        ext_resp = bridge.invoke_template(session_id, "extract_schematic.js")
                        graph = build_graph_from_raw(ext_resp.value or {}, project_path=str(target))
                except EdaBridgeError as exc:
                    summary.warnings.append(f"实时 EDA CLI 不可用（{exc}），已切换本地 .eprj3 原生解析。")

                if graph is None or not graph.components:
                    summary.state_trace.append("Extract(native_eprj3_fallback)")
                    summary.mode = "native_eprj3"
                    summary.warnings.append(
                        "实时 EDA 编辑器未返回工程元件（可能未登录或处于离线状态），已自动降级为本地 .eprj3/.esch2 原生解析。"
                    )
                    graph = load_graph_from_eprj3(target)

            (ev_dir / "step01_design_graph.json").write_text(
                graph.model_dump_json(indent=2), encoding="utf-8"
            )

            # ---- 2. Enrich (Datasheets) ----
            summary.state_trace.append("Enrich")
            extra_specs: dict[str, PartSpec] = {}
            ds_dir = Path(datasheets_dir) if datasheets_dir else (target.parent / "datasheets")
            if ds_dir.exists() and ds_dir.is_dir():
                for pdf in ds_dir.glob("*.pdf"):
                    mpn = pdf.stem.upper()
                    spec = parse_datasheet_to_spec(mpn, pdf, adapter=self.adapter if enable_llm else None)
                    if spec:
                        extra_specs[mpn] = spec
                    else:
                        summary.warnings.append(f"手册 {pdf.name} 未能提取（可能未配置 LLM API Key），已降级使用内置知识库。")

            # ---- 3. Review (Deterministic + LLM) ----
            summary.state_trace.append("Review(deterministic)")
            rule_findings = RuleEngine(extra_specs=extra_specs).run_all(graph)
            all_findings = list(rule_findings)

            if enable_llm and self.adapter:
                summary.state_trace.append("Review(llm)")
                llm_findings, llm_resp = run_llm_semantic_review(
                    graph, rule_findings, self.adapter, extra_specs=extra_specs
                )
                if llm_resp and not llm_resp.ok:
                    summary.warnings.append(f"LLM 审查调用失败已降级: {llm_resp.error}")
                all_findings.extend(llm_findings)
            elif enable_llm and not self.adapter:
                summary.warnings.append("未检测到可用大模型 API Key，本次仅运行确定性规则引擎（R01–R21）。")

            summary.findings = all_findings
            (ev_dir / "step02_findings.json").write_text(
                json.dumps([f.model_dump() for f in all_findings], ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

            # ---- 4. Plan / Execute / Verify ----
            if auto_fix or not dry_run:
                summary.state_trace.append("ExecuteFix")
                if summary.mode == "offline_json":
                    fixed_graph, fix_report = apply_patches_offline(graph, all_findings, dry_run=dry_run)
                    (ev_dir / "step03_fixed_graph.json").write_text(
                        fixed_graph.model_dump_json(indent=2), encoding="utf-8"
                    )
                elif summary.mode == "native_eprj3":
                    fixed_graph, fix_report = apply_patches_eprj3(
                        target, graph, all_findings, dry_run=dry_run, bridge=bridge
                    )
                    (ev_dir / "step03_fixed_graph.json").write_text(
                        fixed_graph.model_dump_json(indent=2), encoding="utf-8"
                    )
                else:
                    assert bridge is not None and session_id is not None
                    fix_report = apply_patches_live(
                        bridge, session_id, graph, all_findings, project_dir=target, dry_run=dry_run
                    )
                summary.fix_report = fix_report
                summary.state_trace.append("Rollback" if fix_report.rolled_back else "Verify")
                (ev_dir / "step03_fix_report.json").write_text(
                    fix_report.model_dump_json(indent=2), encoding="utf-8"
                )

            # ---- 5. Report ----
            summary.state_trace.append("Report")
            self._write_report(ev_dir, summary)
            return summary

        except EdaBridgeError as exc:
            summary.state_trace.append("Diagnose(eda_error)")
            summary.warnings.append(str(exc))
            self._write_report(ev_dir, summary)
            return summary
        finally:
            if bridge and session_id:
                bridge.close_session(session_id, destroy=True)

    @staticmethod
    def _write_report(ev_dir: Path, summary: RunSummary) -> None:
        lines = [
            f"# CircuitGuard Agent 审查报告 (`{summary.run_id}`)",
            "",
            f"- **目标工程**: `{summary.project}`",
            f"- **运行模式**: `{summary.mode}`",
            f"- **使用模型**: `{summary.model_used}`",
            f"- **状态轨迹**: `{' -> '.join(summary.state_trace)}`",
            f"- **检出问题数**: **{len(summary.findings)}**",
            "",
        ]
        if summary.warnings:
            lines.append("## 运行提示 / 降级说明")
            for w in summary.warnings:
                lines.append(f"- {w}")
            lines.append("")

        lines.append("## 审查问题清单")
        if not summary.findings:
            lines.append("未发现电气安全或规则违例。")
        else:
            lines.append("| ID | 规则 | 严重度 | 位置 | 问题描述 | 证据 | 修复建议 |")
            lines.append("|---|---|---|---|---|---|---|")
            for f in summary.findings:
                loc = " / ".join(x for x in (f.location.designator, f.location.pin, f.location.net) if x)
                ev = f.evidence.calculation or f.evidence.quote
                fix_txt = f.fix.summary if f.fix else "需人工评估"
                lines.append(
                    f"| {f.id} | {f.rule_id} | {f.severity.value} | {loc} | {f.message} | {ev} | {fix_txt} |"
                )

        if summary.fix_report:
            fr = summary.fix_report
            lines.extend(
                [
                    "",
                    "## 事务化修复与复验结果",
                    f"- **Dry-run**: `{fr.dry_run}`",
                    f"- **是否回滚**: `{fr.rolled_back}` {fr.rollback_reason}",
                    f"- **修复前/后问题数**: `{fr.before_findings}` -> `{fr.after_findings}`",
                    f"- **修复前/后 DRC 违例**: `{fr.before_drc_violations}` -> `{fr.after_drc_violations}`",
                ]
            )

        rp = ev_dir / "report.md"
        rp.write_text("\n".join(lines) + "\n", encoding="utf-8")
        summary.report_path = str(rp)

        # Also export standalone pure black-and-white print-ready HTML report
        svg_html = ""
        g_file = ev_dir / "step01_design_graph.json"
        if g_file.exists():
            try:
                g_obj = DesignGraph.model_validate_json(g_file.read_text(encoding="utf-8"))
                svg_html = f"<h2>电路拓扑与故障定位图</h2>{render_topology_svg(g_obj, summary.findings)}"
            except Exception:  # noqa: BLE001
                svg_html = ""
        rows_html = ""
        for f in summary.findings:
            loc = " / ".join(x for x in (f.location.designator, f.location.pin, f.location.net) if x)
            ev = f.evidence.calculation or f.evidence.quote
            fix_txt = f.fix.summary if f.fix else "需人工评估"
            rows_html += (
                f"<tr><td>{f.id}</td><td>{f.rule_id}</td><td><span class='b'>"
                f"{f.severity.value}</span></td><td>{loc}</td><td>{f.message}</td>"
                f"<td>{ev}</td><td>{fix_txt}</td></tr>"
            )
        html = f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"/>
<title>CircuitGuard Report - {summary.run_id}</title>
<style>body{{font-family:"SimSun","Microsoft YaHei",system-ui,sans-serif;background:#ffffff;color:#000000;padding:28px;max-width:1100px;margin:0 auto;line-height:1.6}}
h1{{font-size:22px;border-bottom:2px solid #000;padding-bottom:8px;margin-top:0}}
h2{{font-size:16px;border-left:4px solid #000;padding-left:8px;margin-top:22px}}
table{{width:100%;border-collapse:collapse;margin-top:12px;font-size:13px}}
th,td{{border:1px solid #000000;padding:8px;text-align:left;vertical-align:top}}
th{{background:#000000;color:#ffffff;font-weight:700}}
.b{{display:inline-block;padding:1px 6px;border:1px solid #000000;font-weight:700;font-size:12px}}
svg{{filter:grayscale(100%) contrast(140%) invert(100%)}}</style>
</head><body><h1>CircuitGuard 审查报告 ({summary.run_id})</h1>
<p><b>工程:</b> {summary.project} | <b>模式:</b> {summary.mode} | <b>模型:</b> {summary.model_used} | <b>状态:</b> {' → '.join(summary.state_trace)}</p>
{svg_html}
<h2>审查问题清单</h2>
<table><tr><th>ID</th><th>规则</th><th>严重度</th><th>位置</th><th>问题描述</th><th>证据</th><th>修复建议</th></tr>
{rows_html or '<tr><td colspan="7">未发现电气安全或规则违例。</td></tr>'}</table></body></html>"""
        (ev_dir / "report.html").write_text(html, encoding="utf-8")

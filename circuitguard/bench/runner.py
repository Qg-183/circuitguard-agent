"""Multi-model benchmark runner for comparing vendors on identical schematic cases."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Optional

from circuitguard.llm.adapter import load_models_config
from circuitguard.orchestrator import CircuitGuardOrchestrator


def _discover_cases(cases_dir: Path) -> list[tuple[str, Path, dict[str, Any]]]:
    cases: list[tuple[str, Path, dict[str, Any]]] = []
    for case_folder in sorted(cases_dir.iterdir()):
        if not case_folder.is_dir():
            continue
        sch = case_folder / "schematic.json"
        exp = case_folder / "expected.json"
        if sch.exists() and exp.exists():
            expected = json.loads(exp.read_text(encoding="utf-8"))
            cases.append((case_folder.name, sch, expected))
    return cases


def run_benchmark(
    cases_dir: Path = Path("cases"),
    model_keys: Optional[list[str]] = None,
    output_path: Path = Path("bench/report.md"),
) -> Path:
    _, models = load_models_config()
    cases = _discover_cases(cases_dir)

    targets: list[tuple[str, str, str, Optional[str], bool]] = [
        ("deterministic-baseline", "Built-in RuleEngine", "R01-R16 v0.1.0", None, False)
    ]
    if model_keys:
        for k in model_keys:
            if k in models:
                cfg = models[k]
                targets.append((k, cfg.vendor, cfg.model, k, True))
    else:
        for k, cfg in models.items():
            if cfg.is_configured() and cfg.api_key_env:
                targets.append((k, cfg.vendor, cfg.model, k, True))

    rows: list[dict[str, Any]] = []
    for idx, (key_name, vendor, model_ver, mkey, use_llm) in enumerate(targets, start=1):
        print(f"[{idx}/{len(targets)}] Benchmarking {vendor} ({model_ver}) ...", flush=True)
        orch = CircuitGuardOrchestrator(model_key=mkey)
        total_expected = 0
        total_recalled = 0
        false_positives = 0
        total_fixable = 0
        total_fixed = 0
        llm_errors = 0
        t0 = time.perf_counter()

        for _, sch_path, expected in cases:
            summary = orch.run(sch_path, auto_fix=True, dry_run=False, enable_llm=use_llm)
            if use_llm and any("LLM 审查调用失败" in w for w in summary.warnings):
                llm_errors += 1
            exp_rules = set(expected.get("expected_rules") or [])
            found_rules = {f.rule_id for f in summary.findings}
            if exp_rules:
                total_expected += len(exp_rules)
                total_recalled += len(exp_rules & found_rules)
            else:
                false_positives += len(summary.findings)

            if summary.fix_report:
                fixable_here = len([o for o in summary.fix_report.outcomes if o.applied])
                total_fixable += len(summary.fix_report.outcomes)
                total_fixed += fixable_here

        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        recall = (total_recalled / total_expected * 100.0) if total_expected else 100.0
        fix_rate = (total_fixed / total_fixable * 100.0) if total_fixable else 100.0
        passed_all = (llm_errors == 0) and (recall >= 90.0) and (fix_rate >= 80.0) and (false_positives <= 1)
        rows.append(
            {
                "key": key_name,
                "vendor": vendor,
                "model": model_ver,
                "cases": len(cases),
                "recall": f"{recall:.1f}% ({total_recalled}/{total_expected})",
                "fp": false_positives,
                "fix_rate": f"{fix_rate:.1f}% ({total_fixed}/{total_fixable})",
                "elapsed_ms": elapsed_ms,
                "status": "PASS" if passed_all else f"WARN (llm_err={llm_errors})",
            }
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    cmd_models = ",".join(r["key"] for r in rows if r["key"] != "deterministic-baseline")
    repro_cmd = (
        f"circuitguard bench --cases ./cases --models {cmd_models}"
        if cmd_models
        else "circuitguard bench --cases ./cases"
    )
    lines = [
        "# CircuitGuard 原理图审查与修复 Agent — 多模型横向评测报告",
        "",
        f"- **作品版本**: `v0.1.0`",
        f"- **测试集目录**: `{cases_dir}`（共 {len(cases)} 个用例：3 个缺陷注入工程 + 1 个零缺陷对照工程）",
        f"- **复现命令**: `{repro_cmd}`",
        "",
        "| 厂商 | 模型名称及版本 | 用例数 | 预设缺陷检出率 | 对照工程误报数 | 自动修复成功率 | 总耗时 (ms) | 验证状态 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r['vendor']} | `{r['model']}` | {r['cases']} | {r['recall']} | {r['fp']} | {r['fix_rate']} | {r['elapsed_ms']} | **{r['status']}** |"
        )
    lines.extend(
        [
            "",
            "## 测试样例与预期结果说明",
            "",
        ]
    )
    for cname, _, expected in cases:
        exp_list = ", ".join(expected.get("expected_rules") or []) or "无（零误报对照）"
        lines.append(f"- **`{cname}`**: {expected.get('description', '')} — 预期检出: `{exp_list}`")
    lines.append("")

    output_path.write_text("\n".join(lines), encoding="utf-8")
    return output_path

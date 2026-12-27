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

    targets: list[tuple[str, Optional[str], bool]] = [("deterministic-baseline", None, False)]
    if model_keys:
        for k in model_keys:
            if k in models:
                targets.append((f"{models[k].vendor}/{models[k].model}", k, True))
    else:
        for k, cfg in models.items():
            if cfg.is_configured() and cfg.api_key_env:
                targets.append((f"{cfg.vendor}/{cfg.model}", k, True))

    rows: list[dict[str, Any]] = []
    for label, mkey, use_llm in targets:
        orch = CircuitGuardOrchestrator(model_key=mkey)
        total_expected = 0
        total_recalled = 0
        false_positives = 0
        total_fixable = 0
        total_fixed = 0
        t0 = time.perf_counter()

        for cname, sch_path, expected in cases:
            summary = orch.run(sch_path, auto_fix=True, dry_run=False, enable_llm=use_llm)
            exp_rules = set(expected.get("expected_rules") or [])
            found_rules = {f.rule_id for f in summary.findings}
            if exp_rules:
                total_expected += len(exp_rules)
                total_recalled += len(exp_rules & found_rules)
            else:
                # Clean control case (Case 0)
                false_positives += len(summary.findings)

            if summary.fix_report:
                fixable_here = len([o for o in summary.fix_report.outcomes if o.applied])
                total_fixable += len(summary.fix_report.outcomes)
                total_fixed += fixable_here

        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        recall = (total_recalled / total_expected * 100.0) if total_expected else 100.0
        fix_rate = (total_fixed / total_fixable * 100.0) if total_fixable else 100.0
        rows.append(
            {
                "label": label,
                "cases": len(cases),
                "recall": f"{recall:.1f}% ({total_recalled}/{total_expected})",
                "fp": false_positives,
                "fix_rate": f"{fix_rate:.1f}% ({total_fixed}/{total_fixable})",
                "elapsed_ms": elapsed_ms,
            }
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# CircuitGuard Agent 多模型横向评测报告",
        "",
        f"- **测试集目录**: `{cases_dir}`（共 {len(cases)} 个用例）",
        "- **运行命令**: `circuitguard bench --cases ./cases`",
        "",
        "| 模型 / 基线 | 用例数 | 预设缺陷检出率 | 对照工程误报数 | 自动修复成功率 | 总耗时 (ms) |",
        "|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| `{r['label']}` | {r['cases']} | {r['recall']} | {r['fp']} | {r['fix_rate']} | {r['elapsed_ms']} |"
        )
    lines.append("")
    output_path.write_text("\n".join(lines), encoding="utf-8")
    return output_path

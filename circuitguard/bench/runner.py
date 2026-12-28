"""Multi-model benchmark runner for comparing vendors on identical schematic cases."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import shutil
import tempfile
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
        exp = case_folder / "expected.json"
        if not exp.exists():
            continue
        expected = json.loads(exp.read_text(encoding="utf-8"))
        eprj3s = list(case_folder.glob("*.eprj3"))
        if eprj3s:
            cases.append((case_folder.name, eprj3s[0], expected))
            continue
        sch = case_folder / "schematic.json"
        if sch.exists():
            cases.append((case_folder.name, sch, expected))
    return cases


def run_benchmark(
    cases_dir: Path = Path("cases"),
    model_keys: Optional[list[str]] = None,
    output_path: Path = Path("bench/report.md"),
    workers: int = 3,
) -> Path:
    _, models = load_models_config()
    cases = _discover_cases(cases_dir)

    targets: list[tuple[str, str, str, Optional[str], bool]] = [
        ("deterministic-baseline", "Built-in RuleEngine", "R01-R20 v0.1.0", None, False)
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

    def _eval_target(idx_target: tuple[int, tuple[str, str, str, Optional[str], bool]]) -> tuple[int, dict[str, Any]]:
        idx, (key_name, vendor, model_ver, mkey, use_llm) = idx_target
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
            run_target = sch_path
            tmp_bench_dir: Optional[Path] = None
            if sch_path.suffix.lower() == ".eprj3":
                tmp_root = Path("runs") / ".tmp_bench"
                tmp_root.mkdir(parents=True, exist_ok=True)
                tmp_bench_dir = Path(tempfile.mkdtemp(prefix="case_", dir=str(tmp_root)))
                work_proj = tmp_bench_dir / sch_path.parent.name
                shutil.copytree(sch_path.parent, work_proj)
                run_target = work_proj / sch_path.name
            try:
                summary = orch.run(run_target, auto_fix=True, dry_run=False, enable_llm=use_llm)
            finally:
                if tmp_bench_dir and tmp_bench_dir.exists():
                    shutil.rmtree(tmp_bench_dir, ignore_errors=True)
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
        return idx, {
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

    indexed_rows: list[tuple[int, dict[str, Any]]] = []
    max_w = max(1, min(workers, len(targets)))
    if max_w == 1:
        for item in enumerate(targets, start=1):
            indexed_rows.append(_eval_target(item))
    else:
        with ThreadPoolExecutor(max_workers=max_w) as pool:
            futs = [pool.submit(_eval_target, item) for item in enumerate(targets, start=1)]
            for fut in as_completed(futs):
                indexed_rows.append(fut.result())

    indexed_rows.sort(key=lambda x: x[0])
    rows = [r for _, r in indexed_rows]

    output_path.parent.mkdir(parents=True, exist_ok=True)
    cmd_models = ",".join(r["key"] for r in rows if r["key"] != "deterministic-baseline")
    repro_cmd = (
        f"circuitguard bench --cases ./cases --models {cmd_models}"
        if cmd_models
        else "circuitguard bench --cases ./cases"
    )
    n_eprj3 = sum(1 for _, p, _ in cases if p.suffix.lower() == ".eprj3")
    n_clean = sum(1 for _, _, e in cases if not (e.get("expected_rules") or []))
    n_defect = len(cases) - n_clean
    lines = [
        "# CircuitGuard 原理图审查与修复 Agent — 多模型横向评测报告",
        "",
        f"- **作品版本**: `v0.1.0`",
        f"- **测试集目录**: `{cases_dir}`（共 {len(cases)} 个用例：含 {n_eprj3} 个真实 `.eprj3` 工程；{n_defect} 个缺陷注入工程 + {n_clean} 个零缺陷对照工程）",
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

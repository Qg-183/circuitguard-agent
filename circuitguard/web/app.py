"""Local FastAPI Web Dashboard for CircuitGuard Agent."""

from __future__ import annotations

import csv
import io
import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from circuitguard.bench.runner import run_benchmark
from circuitguard.eda import EdaBridge, EdaBridgeError
from circuitguard.graph.eprj3_parser import load_graph_from_eprj3
from circuitguard.graph.extractor import build_graph_from_raw, load_graph_from_json_file
from circuitguard.graph.model import DesignGraph
from circuitguard.graph.svg_render import render_topology_svg
from circuitguard.knowledge.lcsc_catalog import attach_lcsc_recommendations, recommend_lcsc_for_finding
from circuitguard.llm.adapter import ModelAdapter, load_models_config
from circuitguard.orchestrator import CircuitGuardOrchestrator, RunSummary
from circuitguard.review.llm_review import run_llm_semantic_review
from circuitguard.review.rules import RuleEngine
from circuitguard.review.whatif import run_whatif_analysis

app = FastAPI(title="CircuitGuard Agent Web Dashboard")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

STATIC_DIR = Path(__file__).parent / "static"
(STATIC_DIR / "assets").mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

FAVICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
    '<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
    '<stop offset="0%" stop-color="#0ea5e9"/><stop offset="100%" stop-color="#6366f1"/>'
    '</linearGradient></defs>'
    '<rect width="64" height="64" rx="14" fill="url(#g)"/>'
    '<text x="50%" y="54%" dominant-baseline="middle" text-anchor="middle" '
    'fill="#fff" font-family="system-ui,sans-serif" font-size="28" font-weight="800">CG</text>'
    "</svg>"
)

RULE_CATALOG = [
    {"id": "R01", "severity": "致命/错误", "name": "电容耐压降额不足", "desc": "陶瓷 1.5x / 钽电容 2.0x 降额校验，自动升级至下一档标准耐压"},
    {"id": "R02", "severity": "致命/错误", "name": "电阻功耗超过降额上限", "desc": "按封装额定功率 50% 降额计算 P=V²/R，自动反算安全最小 E24 阻值"},
    {"id": "R03", "severity": "致命", "name": "DC-DC/LDO 反馈分压错误", "desc": "Vout=Vfb*(1+R1/R2) 偏差超限，自动反算 E96 标准阻值"},
    {"id": "R04", "severity": "致命/错误", "name": "稳压器输入超限 / 压差不足", "desc": "校验 Vin_max 绝对上限与 LDO 最小压差 Vdropout"},
    {"id": "R05", "severity": "错误", "name": "I2C 总线缺少上拉电阻", "desc": "识别 SDA/SCL（排除 SPI 双模），自动补齐 4.7kΩ 上拉"},
    {"id": "R06", "severity": "警告", "name": "I2C 上拉阻值不合理", "desc": "核查上拉电阻是否在 1kΩ–20kΩ 合理区间"},
    {"id": "R07", "severity": "致命", "name": "跨电压域直连冲突", "desc": "检测 5V 输出直连非 5V 容忍 3.3V IO 引脚"},
    {"id": "R08", "severity": "错误", "name": "关键控制引脚悬空", "desc": "核查 EN/NRST/BOOT/CE 等必接引脚是否悬空"},
    {"id": "R09", "severity": "错误", "name": "Type-C CC1/CC2 缺 5.1k 下拉", "desc": "核查 USB-C Sink Rd 5.1kΩ (±5%) 独立下拉电阻"},
    {"id": "R10", "severity": "警告", "name": "芯片供电缺少去耦电容", "desc": "核查 MCU/传感器 VDD 网络 0.1µF 级对地去耦电容"},
    {"id": "R11", "severity": "致命", "name": "LED 缺少限流电阻", "desc": "检测 LED 直连电源轨并计算推荐 E24 限流电阻"},
    {"id": "R12", "severity": "致命", "name": "芯片电源/地引脚未连接", "desc": "多 VDD/GND 引脚完整供电连接核查"},
    {"id": "R13", "severity": "致命", "name": "充电芯片 PROG 电流超标", "desc": "如 TP4056 I=1200/R_PROG 超 1.0A 自动修正为 1.2k"},
    {"id": "R14", "severity": "警告", "name": "晶振负载电容不匹配", "desc": "计算 Ceff=(C1*C2)/(C1+C2)+3pF 与标称 CL 偏差"},
    {"id": "R15", "severity": "致命", "name": "CH340 5V 供电 V3 引脚误接", "desc": "5V 供电下 V3 误接 5V 检测（应接 0.1µF 退耦到地）"},
    {"id": "R16", "severity": "错误", "name": "重复器件位号", "desc": "检测原理图中重复位号防止网表与 BOM 冲突"},
    {"id": "R17", "severity": "致命/错误", "name": "UART TX/RX 未交叉直连", "desc": "检测多个 TX-TX 短接或 RX-RX 悬空"},
    {"id": "R18", "severity": "警告", "name": "稳压器输出缺少储能电容", "desc": "核查 LDO/Buck 输出轨 ≥1µF 对地滤波电容并可自动补齐"},
    {"id": "R19", "severity": "警告", "name": "单引脚命名信号网络", "desc": "捕获网络标签拼写错误导致的孤立单引脚网络"},
    {"id": "R20", "severity": "致命", "name": "0Ω 电阻短接不同电源轨", "desc": "防止不同电压电源轨被 0Ω 电阻直接短路烧毁"},
    {"id": "R21", "severity": "致命/警告", "name": "LDO 热耗散与结温超标", "desc": "计算 Ploss=(Vin-Vout)*I 与 Tj=25°C+Ploss*RθJA，提前预警热关断"},
]


class RunRequest(BaseModel):
    target: str
    auto_fix: bool = False
    enable_llm: bool = False
    model: Optional[str] = None


class WhatIfRequest(BaseModel):
    target: str
    overrides: dict[str, float]


class OpenEdaRequest(BaseModel):
    target: str


class LiveGraphRequest(BaseModel):
    raw_schematic: dict[str, Any]
    enable_llm: bool = False
    model: Optional[str] = None


class ChatRequest(BaseModel):
    question: str
    target: Optional[str] = None
    raw_schematic: Optional[dict[str, Any]] = None
    history: list[dict[str, str]] = []
    model: Optional[str] = None


def _compute_health_score(findings: list[dict[str, Any]]) -> dict[str, Any]:
    crit = sum(1 for f in findings if f.get("severity") == "致命")
    err = sum(1 for f in findings if f.get("severity") == "错误")
    warn = sum(1 for f in findings if f.get("severity") == "警告")
    score = max(0, 100 - crit * 30 - err * 15 - warn * 5)
    if crit > 0:
        verdict, level = f"高危 · 暂勿打板（存在 {crit} 项致命风险）", "danger"
    elif err > 0:
        verdict, level = f"存在 {err} 项电气错误 · 建议一键修复后打板", "warn"
    elif warn > 0:
        verdict, level = f"基本健康 · 有 {warn} 项优化建议", "ok"
    else:
        verdict, level = "体检满分 · 可以放心打板！", "perfect"
    return {"score": score, "verdict": verdict, "level": level, "critical": crit, "error": err, "warning": warn}


@app.get("/favicon.ico")
def favicon() -> Response:
    return Response(content=FAVICON_SVG, media_type="image/svg+xml")


@app.get("/api/health")
def api_health() -> dict[str, Any]:
    return {"ok": True, "app": "CircuitGuard", "version": "1.0"}


@app.get("/api/rules")
def api_rules() -> list[dict[str, str]]:
    return RULE_CATALOG


@app.get("/api/doctor")
def api_doctor() -> dict[str, Any]:
    try:
        bridge = EdaBridge()
        doc = bridge.doctor()
        mode = bridge.mode_query()
        return {
            "ok": True,
            "executable": str(bridge.installation.executable),
            "version": bridge.installation.version,
            "doctor": doc.value,
            "mode": mode.value,
        }
    except EdaBridgeError as exc:
        return {"ok": False, "error": str(exc)}


@app.get("/api/models")
def api_models() -> dict[str, Any]:
    default_key, models = load_models_config()
    items = [
        {
            "key": k,
            "vendor": cfg.vendor,
            "model": cfg.model,
            "configured": cfg.is_configured(),
        }
        for k, cfg in models.items()
    ]
    return {"default": default_key, "models": items}


@app.get("/api/discover-local")
def api_discover_local() -> list[dict[str, str]]:
    """Auto-discover the user's real JLCEDA Pro .eprj3 projects on disk."""
    roots = [
        Path("E:/比赛/嘉立创/eda-projects"),
        Path("E:/比赛/嘉立创/competition-resources/using-easyeda-cli-to-design-pcb-with-ai/board"),
        Path.home() / "Documents" / "LCEDA-Pro" / "projects",
    ]
    found: list[dict[str, str]] = []
    seen: set[str] = set()
    for root in roots:
        if not root.exists():
            continue
        for ep in root.rglob("*.eprj3"):
            norm = str(ep.resolve())
            if norm in seen:
                continue
            seen.add(norm)
            found.append({"name": f"[本机工程] {ep.parent.name}/{ep.name}", "path": norm})
    return found[:30]


@app.post("/api/pick-file")
def api_pick_file() -> dict[str, Any]:
    """Open native OS file dialog so non-technical hardware engineers can pick a local .eprj3/.esch2/.json."""
    try:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        chosen = filedialog.askopenfilename(
            title="选择嘉立创EDA工程 (.eprj3 / .esch2) 或测试文件 (.json)",
            filetypes=[
                ("嘉立创EDA工程", "*.eprj3 *.esch2"),
                ("测试原理图 JSON", "*.json"),
                ("所有文件", "*.*"),
            ],
        )
        root.destroy()
        return {"ok": bool(chosen), "path": chosen or ""}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "path": "", "error": str(exc)}


@app.post("/api/upload")
async def api_upload(file: UploadFile = File(...)) -> dict[str, Any]:
    """Accept drag-and-drop .esch2 or .json schematic file and stage it inside E: runs/.uploads/."""
    fname = Path(file.filename or "uploaded.json").name
    ext = Path(fname).suffix.lower()
    if ext not in {".esch2", ".json"}:
        raise HTTPException(status_code=400, detail="支持拖拽上传 .esch2 原理图文件或 .json 测试文件")
    up_dir = Path("runs") / ".uploads" / Path(fname).stem
    up_dir.mkdir(parents=True, exist_ok=True)
    if ext == ".esch2":
        sch_dir = up_dir / "sch" / "Schematic1"
        sch_dir.mkdir(parents=True, exist_ok=True)
        dest = sch_dir / fname
        dest.write_bytes(await file.read())
        manifest = up_dir / f"{Path(fname).stem}.eprj3"
        manifest.write_text(json.dumps({"name": Path(fname).stem}, ensure_ascii=False), encoding="utf-8")
        return {"ok": True, "path": str(manifest.resolve()), "name": fname}
    dest = up_dir / fname
    dest.write_bytes(await file.read())
    return {"ok": True, "path": str(dest.resolve()), "name": fname}


@app.post("/api/open-in-eda")
def api_open_in_eda(req: OpenEdaRequest) -> dict[str, Any]:
    p = Path(req.target)
    if not p.exists() or p.suffix.lower() != ".eprj3":
        raise HTTPException(status_code=400, detail="仅支持在嘉立创EDA中打开真实 .eprj3 工程")
    try:
        bridge = EdaBridge()
        sid = bridge.open_project(p, headless=False)
        return {"ok": True, "sessionId": sid}
    except EdaBridgeError as exc:
        return {"ok": False, "error": str(exc)}


@app.get("/api/cases")
def api_cases() -> list[dict[str, str]]:
    cases_dir = Path("cases")
    if not cases_dir.exists():
        return []
    out = []
    for d in sorted(cases_dir.iterdir()):
        if not d.is_dir():
            continue
        eprj3s = list(d.glob("*.eprj3"))
        if eprj3s:
            out.append({"name": f"{d.name} (真实 .eprj3)", "path": str(eprj3s[0])})
            continue
        sch = d / "schematic.json"
        if sch.exists():
            out.append({"name": d.name, "path": str(sch)})
    return out


@app.get("/api/runs")
def api_runs() -> list[dict[str, str]]:
    runs_dir = Path("runs")
    if not runs_dir.exists():
        return []
    items = []
    for d in sorted(runs_dir.iterdir(), reverse=True):
        if d.is_dir() and (d / "report.html").exists():
            items.append({"id": d.name, "html_url": f"/api/runs/{d.name}/report.html"})
    return items[:15]


@app.get("/api/runs/{run_name}/report.html")
def api_run_html(run_name: str):
    p = Path("runs") / run_name / "report.html"
    if not p.exists():
        raise HTTPException(status_code=404, detail="报告不存在")
    return FileResponse(p, media_type="text/html")


@app.get("/api/runs/{run_name}/findings.csv")
def api_run_csv(run_name: str):
    fp = Path("runs") / run_name / "step02_findings.json"
    if not fp.exists():
        raise HTTPException(status_code=404, detail="审查结果不存在")
    findings = json.loads(fp.read_text(encoding="utf-8"))
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "ID", "规则", "严重度", "位号", "引脚", "网络", "问题描述",
        "证据/计算依据", "修复建议", "推荐立创料号(LCSC)", "替料规格", "立创商城链接",
    ])
    for f in findings:
        loc = f.get("location") or {}
        ev = f.get("evidence") or {}
        fix = f.get("fix") or {}
        lcsc = f.get("lcsc") or recommend_lcsc_for_finding(f) or {}
        writer.writerow([
            f.get("id", ""),
            f.get("rule_id", ""),
            f.get("severity", ""),
            loc.get("designator", ""),
            loc.get("pin", ""),
            loc.get("net", ""),
            f.get("message", ""),
            ev.get("calculation") or ev.get("quote") or "",
            fix.get("summary", "需人工评估") if fix else "需人工评估",
            lcsc.get("lcsc_id", ""),
            lcsc.get("spec", ""),
            lcsc.get("url", ""),
        ])
    return PlainTextResponse(
        content="\ufeff" + buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{run_name}_findings.csv"'},
    )


@app.post("/api/whatif")
def api_whatif(req: WhatIfRequest) -> dict[str, Any]:
    target = Path(req.target)
    if not target.exists():
        raise HTTPException(status_code=404, detail=f"路径不存在: {req.target}")
    rep = run_whatif_analysis(target, req.overrides)
    return rep.model_dump()


@app.get("/api/bench/latest")
def api_bench_latest() -> dict[str, Any]:
    """Return the latest saved multi-model benchmark report if present."""
    rp = Path("bench/report.md")
    if not rp.exists():
        return {"ok": False, "path": str(rp), "markdown": "", "rows": []}
    md = rp.read_text(encoding="utf-8")
    rows: list[list[str]] = []
    for line in md.splitlines():
        s = line.strip()
        if s.startswith("|") and s.endswith("|") and not set(s.replace("|", "").replace("-", "").replace(":", "").strip()) == set():
            cells = [c.strip() for c in s.strip("|").split("|")]
            if cells and cells[0] not in {"模型 Key", "模型"}:
                rows.append(cells)
    return {"ok": True, "path": str(rp), "markdown": md, "rows": rows}


@app.post("/api/bench")
def api_bench() -> dict[str, Any]:
    out = run_benchmark(cases_dir=Path("cases"), output_path=Path("bench/report.md"))
    return {"ok": True, "path": str(out), "markdown": out.read_text(encoding="utf-8")}


def _stage_demo_sandbox_if_builtin(target: Path) -> tuple[Path, bool]:
    """Protect built-in cases/ fixtures during Web auto-fix so repeated demos stay reproducible."""
    cases_root = Path("cases").resolve()
    resolved = target.resolve()
    try:
        resolved.relative_to(cases_root)
    except ValueError:
        return target, False

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    sandbox_base = Path("runs") / ".demo_sandbox" / f"{stamp}_{resolved.parent.name}"
    if resolved.suffix.lower() == ".eprj3":
        shutil.copytree(resolved.parent, sandbox_base)
        return sandbox_base / resolved.name, True
    sandbox_base.mkdir(parents=True, exist_ok=True)
    dst = sandbox_base / resolved.name
    shutil.copy2(resolved, dst)
    ds_src = resolved.parent / "datasheets"
    if ds_src.exists() and ds_src.is_dir():
        shutil.copytree(ds_src, sandbox_base / "datasheets")
    return dst, True


@app.post("/api/run")
def api_run(req: RunRequest) -> dict[str, Any]:
    target = Path(req.target)
    if not target.exists():
        raise HTTPException(status_code=404, detail=f"路径不存在: {req.target}")
    effective_target = target
    sandbox_demo = False
    if req.auto_fix:
        effective_target, sandbox_demo = _stage_demo_sandbox_if_builtin(target)

    orch = CircuitGuardOrchestrator(model_key=req.model)
    summary = orch.run(
        effective_target,
        auto_fix=req.auto_fix,
        dry_run=not req.auto_fix,
        enable_llm=req.enable_llm,
    )
    payload = summary.model_dump()
    payload["sandbox_demo"] = sandbox_demo
    graph_file = Path(summary.evidence_dir) / "step01_design_graph.json"
    if graph_file.exists():
        g_raw = graph_file.read_text(encoding="utf-8")
        gdata = json.loads(g_raw)
        nets = gdata.get("nets") or {}
        payload["stats"] = {
            "components": len(gdata.get("components") or []),
            "nets": len(nets),
            "power_rails": [
                {"name": k, "voltage": v.get("voltage"), "pins": len(v.get("pins") or [])}
                for k, v in nets.items()
                if v.get("is_power")
            ],
        }
        try:
            g_obj = DesignGraph.model_validate(gdata)
            payload["topology_svg"] = render_topology_svg(g_obj, summary.findings)
        except Exception:  # noqa: BLE001
            payload["topology_svg"] = ""
    fixed_graph_file = Path(summary.evidence_dir) / "step03_fixed_graph.json"
    if fixed_graph_file.exists():
        try:
            fg_obj = DesignGraph.model_validate_json(fixed_graph_file.read_text(encoding="utf-8"))
            after_findings = RuleEngine().run_all(fg_obj)
            payload["after_topology_svg"] = render_topology_svg(fg_obj, after_findings)
        except Exception:  # noqa: BLE001
            payload["after_topology_svg"] = ""
    run_folder = Path(summary.evidence_dir).name
    attach_lcsc_recommendations(payload.get("findings") or [])
    payload["health"] = _compute_health_score(payload.get("findings") or [])
    payload["html_report_url"] = f"/api/runs/{run_folder}/report.html"
    payload["csv_report_url"] = f"/api/runs/{run_folder}/findings.csv"
    return payload


def _load_graph_any(target: Optional[str], raw_schematic: Optional[dict[str, Any]]) -> Optional[DesignGraph]:
    if raw_schematic:
        return build_graph_from_raw(raw_schematic, project_path="live_eda_canvas")
    if target:
        p = Path(target)
        if p.exists():
            if p.suffix.lower() == ".json":
                return load_graph_from_json_file(p)
            return load_graph_from_eprj3(p)
    return None


@app.post("/api/review-live-graph")
def api_review_live_graph(req: LiveGraphRequest) -> dict[str, Any]:
    """Review a live schematic graph pushed directly from the JLCEDA Pro .eext embedded window."""
    graph = build_graph_from_raw(req.raw_schematic, project_path="live_eda_canvas")
    findings = RuleEngine().run_all(graph)
    model_used = "deterministic-only"
    warnings: list[str] = []

    if req.enable_llm:
        default_key, models = load_models_config()
        key = req.model or default_key
        cfg = models.get(key)
        if cfg and cfg.is_configured():
            adapter = ModelAdapter(cfg)
            model_used = f"{cfg.vendor}/{cfg.model}"
            llm_findings, llm_resp = run_llm_semantic_review(graph, findings, adapter)
            if llm_resp and not llm_resp.ok:
                warnings.append(f"LLM 审查已降级: {llm_resp.error}")
            findings.extend(llm_findings)
        else:
            warnings.append("未检测到可用大模型 API Key，本次仅运行 21 条确定性规则引擎。")

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_folder = f"{stamp}_live_eda_canvas"
    ev_dir = Path("runs") / run_folder
    ev_dir.mkdir(parents=True, exist_ok=True)
    (ev_dir / "step01_design_graph.json").write_text(graph.model_dump_json(indent=2), encoding="utf-8")
    finding_dicts = attach_lcsc_recommendations([f.model_dump() for f in findings])
    (ev_dir / "step02_findings.json").write_text(
        json.dumps(finding_dicts, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    summary = RunSummary(
        run_id=run_folder,
        project=graph.project_name or "嘉立创实时画布",
        mode="live_eda_iframe",
        model_used=model_used,
        state_trace=["Extract(live_eda_iframe)", "Review(deterministic)" + ("+LLM" if req.enable_llm else ""), "Report"],
        findings=findings,
        warnings=warnings,
        evidence_dir=str(ev_dir),
    )
    CircuitGuardOrchestrator._write_report(ev_dir, summary)

    payload = summary.model_dump()
    payload["findings"] = finding_dicts
    payload["stats"] = {
        "components": len(graph.components),
        "nets": len(graph.nets),
        "power_rails": [
            {"name": k, "voltage": v.voltage, "pins": len(v.pins)}
            for k, v in graph.nets.items()
            if v.is_power
        ],
    }
    payload["topology_svg"] = render_topology_svg(graph, findings)
    payload["health"] = _compute_health_score(finding_dicts)
    payload["html_report_url"] = f"/api/runs/{run_folder}/report.html"
    payload["csv_report_url"] = f"/api/runs/{run_folder}/findings.csv"
    return payload


def _deterministic_chat_fallback(question: str, graph: Optional[DesignGraph], findings: list[dict[str, Any]]) -> str:
    """Zero-dependency offline fallback when no LLM API key is configured or network fails."""
    q = question.strip()
    lines: list[str] = []
    if graph:
        rails = [f"{k}({v.voltage}V)" for k, v in graph.nets.items() if v.is_power and v.voltage is not None]
        lines.append(f"**当前工程概览**：`{graph.project_name}` 共 {len(graph.components)} 个器件、{len(graph.nets)} 条网络，电源轨：{', '.join(rails) or '未标注'}。")
    if not findings:
        lines.append("✅ 当前 21 条确定性电气安全规则未检出缺陷（零误报），可以直接准备打板。")
        return "\n\n".join(lines)

    # Check if user asked about specific designators or BOM/LCSC
    q_up = q.upper()
    matched = [
        f for f in findings
        if (f.get("location") or {}).get("designator") and str((f.get("location") or {}).get("designator")).upper() in q_up
    ]
    target_list = matched or findings
    if any(kw in q for kw in ("料号", "立创", "BOM", "替料", "买", "选型", "商城")):
        lines.append("**立创基础库推荐整改替料清单**：")
        for f in target_list:
            loc = (f.get("location") or {}).get("designator") or "-"
            lcsc = f.get("lcsc") or recommend_lcsc_for_finding(f)
            if lcsc:
                lines.append(f"- `{loc}`（{f.get('rule_id')}）：推荐 **`{lcsc['lcsc_id']}`** — {lcsc['spec']}（{lcsc['url']}）")
        return "\n".join(lines)

    lines.append(f"**针对当前检出的 {len(target_list)} 项关键风险解析**：")
    for f in target_list[:6]:
        loc = "/".join(x for x in ((f.get("location") or {}).get("designator"), (f.get("location") or {}).get("net")) if x)
        fix_txt = (f.get("fix") or {}).get("summary") or "需人工评估改型"
        lcsc = f.get("lcsc") or recommend_lcsc_for_finding(f)
        lcsc_txt = f" | 立创推荐：`{lcsc['lcsc_id']}`（{lcsc['spec']}）" if lcsc else ""
        lines.append(f"- **[{f.get('severity')}] {f.get('rule_id')} · `{loc}`**：{f.get('message')}\n  - 修复建议：{fix_txt}{lcsc_txt}")
    return "\n".join(lines)


@app.post("/api/chat")
def api_chat(req: ChatRequest) -> dict[str, Any]:
    """Context-aware AI Hardware Copilot Q&A grounded in the active schematic graph and findings."""
    q = req.question.strip()
    if not q:
        raise HTTPException(status_code=400, detail="请输入你的问题")

    graph = _load_graph_any(req.target, req.raw_schematic)
    findings_raw = RuleEngine().run_all(graph) if graph else []
    findings = attach_lcsc_recommendations([f.model_dump() for f in findings_raw])

    # Build grounded engineering context for LLM
    ctx_parts: list[str] = []
    if graph:
        rails = [f"{k}={v.voltage}V" for k, v in graph.nets.items() if v.is_power and v.voltage is not None]
        comps = [f"{c.designator}({c.value or c.name}, {c.footprint})" for c in graph.components[:40]]
        ctx_parts.append(f"工程: {graph.project_name} | 器件数: {len(graph.components)} | 网络数: {len(graph.nets)}")
        ctx_parts.append(f"电源轨: {', '.join(rails) or '无'}")
        ctx_parts.append(f"主要器件: {', '.join(comps)}")
    if findings:
        f_lines = []
        for f in findings[:12]:
            loc = (f.get("location") or {}).get("designator") or (f.get("location") or {}).get("net") or "-"
            lcsc = f.get("lcsc") or {}
            f_lines.append(
                f"[{f['severity']}] {f['rule_id']} {loc}: {f['message']} "
                f"(修复: {(f.get('fix') or {}).get('summary', '人工评估')}; "
                f"立创推荐: {lcsc.get('lcsc_id', '')} {lcsc.get('spec', '')})"
            )
        ctx_parts.append("确定性规则检出问题:\n" + "\n".join(f_lines))
    else:
        ctx_parts.append("确定性规则检出问题: 0 项（当前电路通过 R01-R21 全部核查）。")

    default_key, models = load_models_config()
    key = req.model or default_key
    cfg = models.get(key)
    if cfg and cfg.is_configured():
        adapter = ModelAdapter(cfg)
        sys_prompt = (
            "你是 CircuitGuard 芯盾硬件副驾驶，专注嘉立创EDA原理图审查、器件选型与打板前风控。"
            "必须严格基于以下真实电路上下文回答，直接引用真实位号（如 C1/R1/U1）、数值公式与立创基础库料号，"
            "严禁编造不存在的器件或参数。回答简洁清晰、分条列出。\n\n" + "\n".join(ctx_parts)
        )
        hist_text = ""
        for h in req.history[-4:]:
            role = "工程师" if h.get("role") == "user" else "芯盾"
            hist_text += f"{role}: {h.get('content', '')}\n"
        user_prompt = (f"对话上下文:\n{hist_text}\n当前问题: {q}") if hist_text else q
        resp = adapter.chat(sys_prompt, user_prompt, json_mode=False)
        if resp.ok and resp.content.strip():
            return {
                "ok": True,
                "answer": resp.content.strip(),
                "model_used": f"{cfg.vendor}/{cfg.model}",
                "fallback": False,
            }

    return {
        "ok": True,
        "answer": _deterministic_chat_fallback(q, graph, findings),
        "model_used": "deterministic-copilot",
        "fallback": True,
    }


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return (STATIC_DIR / "index.html").read_text(encoding="utf-8")

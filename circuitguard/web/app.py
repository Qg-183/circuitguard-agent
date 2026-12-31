"""Local FastAPI Web Dashboard for CircuitGuard Agent."""

from __future__ import annotations

import base64
import csv
import io
import json
import mimetypes
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

# Ensure Windows registry quirks never serve .svg as text/plain
mimetypes.add_type("image/svg+xml", ".svg")

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from circuitguard.bench.runner import run_benchmark
from circuitguard.eda import EdaBridge, EdaBridgeError
from circuitguard.graph.eprj3_parser import load_graph_from_eprj3
from circuitguard.graph.extractor import build_graph_from_raw, load_graph_from_json_file
from circuitguard.graph.model import DesignGraph
from circuitguard.graph.svg_render import render_topology_svg
from circuitguard.knowledge.lcsc_catalog import attach_lcsc_recommendations, recommend_lcsc_for_finding
from circuitguard.llm.adapter import ModelAdapter, ModelConfig, load_models_config
from circuitguard.orchestrator import CircuitGuardOrchestrator, RunSummary
from circuitguard.review.llm_review import run_llm_semantic_review
from circuitguard.review.rules import RuleEngine
from circuitguard.review.physics_sim import run_physics_simulation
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


class PhysicsSimRequest(BaseModel):
    target: str
    samples: int = 2000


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
    image_base64: Optional[str] = None
    history: list[dict[str, str]] = []
    model: Optional[str] = None


class WindowPinRequest(BaseModel):
    pinned: bool


class WindowStateRequest(BaseModel):
    state: str = "minimize"  # minimize | restore


class SyncCanvasRequest(BaseModel):
    updates: list[dict[str, Any]]
    focus_designator: Optional[str] = None
    silent: bool = False


_WINDOW_PINNED: bool = False


def set_circuitguard_window_topmost(pinned: bool) -> int:
    """Set or unset HWND_TOPMOST on all visible CircuitGuard windows on Windows."""
    global _WINDOW_PINNED
    _WINDOW_PINNED = bool(pinned)
    if sys.platform != "win32":
        return 0
    import ctypes

    user32 = ctypes.windll.user32
    hwnd_insert = -1 if pinned else -2  # HWND_TOPMOST / HWND_NOTOPMOST
    swp_flags = 0x0001 | 0x0002 | 0x0040  # SWP_NOSIZE | SWP_NOMOVE | SWP_SHOWWINDOW
    hwnds = _find_circuitguard_windows()
    for h in hwnds:
        user32.SetWindowPos(h, hwnd_insert, 0, 0, 0, 0, swp_flags)
    return len(hwnds)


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


@app.post("/api/physics-sim")
def api_physics_sim(req: PhysicsSimRequest) -> dict[str, Any]:
    """Run Monte Carlo Yield + MLCC DC-Bias + I2C Rise-Time + LDO Thermal Sweep + Pareto BOM Optimizer."""
    target = Path(req.target)
    if not target.exists():
        raise HTTPException(status_code=404, detail=f"路径不存在: {req.target}")
    samples = max(200, min(5000, int(req.samples or 2000)))
    rep = run_physics_simulation(target, samples=samples)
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


def _find_circuitguard_windows() -> list[int]:
    """Locate visible top-level CircuitGuard browser/app window HWNDs on Windows."""
    if sys.platform != "win32":
        return []
    import ctypes

    user32 = ctypes.windll.user32
    hwnds: list[int] = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def _cb(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value
        if "CircuitGuard" in title or "127.0.0.1:8765" in title:
            hwnds.append(int(hwnd))
        return True

    user32.EnumWindows(WNDENUMPROC(_cb), 0)
    return hwnds


def _grab_desktop_jpeg(out_path: Path) -> bool:
    """Capture primary desktop screenshot to JPEG via ffmpeg (fast) or Windows .NET fallback."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg and Path(r"D:\tools\ffmpeg\bin\ffmpeg.exe").exists():
        ffmpeg = r"D:\tools\ffmpeg\bin\ffmpeg.exe"
    if ffmpeg:
        proc = subprocess.run(
            [
                ffmpeg, "-y", "-f", "gdigrab", "-i", "desktop", "-frames:v", "1",
                "-vf", "scale='min(1024,iw)':-2", "-q:v", "5", str(out_path),
            ],
            capture_output=True,
            timeout=10,
        )
        if proc.returncode == 0 and out_path.exists() and out_path.stat().st_size > 1000:
            return True

    if sys.platform == "win32":
        ps = (
            "Add-Type -AssemblyName System.Windows.Forms,System.Drawing; "
            "$b=[System.Windows.Forms.Screen]::PrimaryScreen.Bounds; "
            "$bmp=New-Object System.Drawing.Bitmap $b.Width,$b.Height; "
            "$g=[System.Drawing.Graphics]::FromImage($bmp); "
            "$g.CopyFromScreen($b.Location,[System.Drawing.Point]::Empty,$b.Size); "
            f"$bmp.Save('{out_path.as_posix()}',[System.Drawing.Imaging.ImageFormat]::Jpeg); "
            "$g.Dispose(); $bmp.Dispose()"
        )
        proc = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=12)
        if proc.returncode == 0 and out_path.exists() and out_path.stat().st_size > 1000:
            return True
    return False


@app.post("/api/capture-screen")
def api_capture_screen() -> dict[str, Any]:
    """Minimize CircuitGuard window -> capture underlying JLCEDA schematic -> restore window."""
    cap_dir = Path("runs") / ".captures"
    cap_dir.mkdir(parents=True, exist_ok=True)
    fname = f"cap_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.jpg"
    out_path = cap_dir / fname

    hidden_hwnds: list[int] = []
    if sys.platform == "win32":
        import ctypes

        user32 = ctypes.windll.user32
        hidden_hwnds = _find_circuitguard_windows()
        for h in hidden_hwnds:
            user32.ShowWindow(h, 6)  # SW_MINIMIZE
        if hidden_hwnds:
            time.sleep(0.35)

    ok = False
    try:
        ok = _grab_desktop_jpeg(out_path)
    finally:
        if sys.platform == "win32" and hidden_hwnds:
            import ctypes

            user32 = ctypes.windll.user32
            for h in hidden_hwnds:
                user32.ShowWindow(h, 9)  # SW_RESTORE
                user32.SetForegroundWindow(h)
            if _WINDOW_PINNED:
                set_circuitguard_window_topmost(True)

    if not ok or not out_path.exists():
        return {"ok": False, "error": "截屏失败，请检查屏幕权限或使用 Ctrl+V 粘贴截图"}

    raw_bytes = out_path.read_bytes()
    b64 = base64.b64encode(raw_bytes).decode("ascii")
    return {
        "ok": True,
        "filename": fname,
        "image_url": f"/api/captures/{fname}",
        "image_base64": f"data:image/jpeg;base64,{b64}",
        "bytes": len(raw_bytes),
    }


@app.get("/api/window-pin")
def api_get_window_pin() -> dict[str, Any]:
    return {"ok": True, "pinned": _WINDOW_PINNED}


@app.post("/api/window-pin")
def api_set_window_pin(req: WindowPinRequest) -> dict[str, Any]:
    count = set_circuitguard_window_topmost(req.pinned)
    return {"ok": True, "pinned": _WINDOW_PINNED, "windows": count}


@app.post("/api/window-state")
def api_set_window_state(req: WindowStateRequest) -> dict[str, Any]:
    """Minimize or restore the CircuitGuard floating window above JLCEDA Pro."""
    if sys.platform != "win32":
        return {"ok": True, "state": req.state, "windows": 0}
    import ctypes

    user32 = ctypes.windll.user32
    hwnds = _find_circuitguard_windows()
    st = (req.state or "minimize").strip().lower()
    for h in hwnds:
        if st == "minimize":
            user32.ShowWindow(h, 6)  # SW_MINIMIZE
        else:
            user32.ShowWindow(h, 9)  # SW_RESTORE
            user32.SetForegroundWindow(h)
    if st != "minimize" and _WINDOW_PINNED:
        set_circuitguard_window_topmost(True)
    return {"ok": True, "state": st, "windows": len(hwnds)}


def _run_live_eda_js(js_body: str, args_payload: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    """Execute inline JS safely against the currently open visible JLCEDA Pro desktop session."""
    import tempfile

    bridge = EdaBridge()
    sessions = bridge.session_list().value or []
    alive = next((s for s in sessions if isinstance(s, dict) and s.get("status") == "alive"), None)
    if not alive or not alive.get("sessionId"):
        return {"ok": False, "error": "未检测到正在运行的嘉立创EDA画布会话"}
    sid = str(alive["sessionId"])
    tmp_dir = Path("runs") / ".eda_js_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    header = f"const args = {json.dumps(args_payload or {}, ensure_ascii=False)};\n"
    with tempfile.NamedTemporaryFile("w", suffix=".js", dir=tmp_dir, delete=False, encoding="utf-8") as tf:
        tf.write(header + js_body)
        js_file = Path(tf.name)
    try:
        resp = bridge._run_json(["invoke", "--session", sid, "--code-file", js_file.resolve().as_posix()], tag="live_canvas", timeout=20.0)
        return {"ok": resp.ok, "value": resp.value, "error": resp.error}
    finally:
        js_file.unlink(missing_ok=True)


class FocusDesignatorRequest(BaseModel):
    designator: Optional[str] = None  # None or "ALL" zooms to full schematic


class EdaGuideRequest(BaseModel):
    designator: Optional[str] = None
    message: str
    msg_type: str = "warn"  # info | warn | success | error
    timer: int = 8


@app.post("/api/eda-guide")
def api_eda_guide(req: EdaGuideRequest) -> dict[str, Any]:
    """Zoom to component (optional) and show native operational guidance toast inside JLCEDA Pro."""
    try:
        des = (req.designator or "").strip().upper()
        js = (
            "await eda.dmt_Project.waitForReady();\n"
            "if (args.designator && args.designator !== 'ALL') {\n"
            "  const comps = (await eda.sch_PrimitiveComponent.getAll()) || [];\n"
            "  const c = comps.find(x => String(x.getState_Designator ? x.getState_Designator() : x.designator || '').trim().toUpperCase() === args.designator);\n"
            "  if (c) {\n"
            "    const pid = c.getState_PrimitiveId ? c.getState_PrimitiveId() : c.primitiveId;\n"
            "    const cx = c.getState_X ? c.getState_X() : c.x;\n"
            "    const cy = c.getState_Y ? c.getState_Y() : c.y;\n"
            "    try { await eda.sch_SelectControl.clearSelected(); } catch (_) {}\n"
            "    try { await eda.sch_SelectControl.doSelectPrimitives([pid]); } catch (_) {}\n"
            "    if (typeof cx === 'number' && typeof cy === 'number') {\n"
            "      try { await eda.dmt_EditorControl.zoomToRegion(cx - 140, cx + 140, cy + 125, cy - 85); } catch (_) { try { await eda.dmt_EditorControl.zoomToSelectedPrimitives(); } catch (_) {} }\n"
            "    } else {\n"
            "      try { await eda.dmt_EditorControl.zoomToSelectedPrimitives(); } catch (_) {}\n"
            "    }\n"
            "  }\n"
            "}\n"
            "if (eda.sys_Message && typeof eda.sys_Message.showToastMessage === 'function') {\n"
            "  eda.sys_Message.showToastMessage(args.message, args.msg_type || 'info', args.timer || 8);\n"
            "}\n"
            "return { guided: true, designator: args.designator };\n"
        )
        return _run_live_eda_js(js, {"designator": des, "message": req.message, "msg_type": req.msg_type, "timer": req.timer})
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}


@app.post("/api/eda-focus")
def api_eda_focus(req: FocusDesignatorRequest) -> dict[str, Any]:
    """Highlight and zoom to a specific component (e.g. C1, R3) or full schematic inside JLCEDA Pro."""
    try:
        des = (req.designator or "").strip().upper()
        if not des or des == "ALL":
            js = (
                "await eda.dmt_Project.waitForReady();\n"
                "try { await eda.sch_SelectControl.clearSelected(); } catch (_) {}\n"
                "try { await eda.dmt_EditorControl.zoomToAllPrimitives(); } catch (_) {}\n"
                "return { mode: 'all' };\n"
            )
            return _run_live_eda_js(js)
        js = (
            "await eda.dmt_Project.waitForReady();\n"
            "const comps = (await eda.sch_PrimitiveComponent.getAll()) || [];\n"
            "const c = comps.find(x => String(x.getState_Designator ? x.getState_Designator() : x.designator || '').trim().toUpperCase() === args.designator);\n"
            "if (!c) return { found: false, designator: args.designator };\n"
            "const pid = c.getState_PrimitiveId ? c.getState_PrimitiveId() : c.primitiveId;\n"
            "const cx = c.getState_X ? c.getState_X() : c.x;\n"
            "const cy = c.getState_Y ? c.getState_Y() : c.y;\n"
            "try { await eda.sch_SelectControl.clearSelected(); } catch (_) {}\n"
            "await eda.sch_SelectControl.doSelectPrimitives([pid]);\n"
            "if (typeof cx === 'number' && typeof cy === 'number') {\n"
            "  try { await eda.dmt_EditorControl.zoomToRegion(cx - 140, cx + 140, cy + 125, cy - 85); } catch (_) { await eda.dmt_EditorControl.zoomToSelectedPrimitives(); }\n"
            "} else {\n"
            "  await eda.dmt_EditorControl.zoomToSelectedPrimitives();\n"
            "}\n"
            "return { found: true, designator: args.designator, pid };\n"
        )
        return _run_live_eda_js(js, {"designator": des})
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}


@app.post("/api/sync-eda-canvas")
def api_sync_eda_canvas(req: SyncCanvasRequest) -> dict[str, Any]:
    """Push fixed component properties live into the open JLCEDA Pro canvas, save, and zoom to focus."""
    try:
        js_code = (
            "await eda.dmt_Project.waitForReady();\n"
            "const comps = (await eda.sch_PrimitiveComponent.getAll()) || [];\n"
            "const updated = [];\n"
            "let focusId = null;\n"
            "let focusComp = null;\n"
            "for (const u of (args.updates || [])) {\n"
            "  const target = String(u.designator || '').trim().toUpperCase();\n"
            "  const c = comps.find(x => String(x.getState_Designator ? x.getState_Designator() : x.designator || '').trim().toUpperCase() === target);\n"
            "  if (!c) continue;\n"
            "  const pid = c.getState_PrimitiveId ? c.getState_PrimitiveId() : c.primitiveId;\n"
            "  const oldProps = (c.getState_OtherProperty ? c.getState_OtherProperty() : c.otherProperty) || {};\n"
            "  const merged = Object.assign({}, oldProps, u.properties || {});\n"
            "  await eda.sch_PrimitiveComponent.modify(pid, { otherProperty: merged });\n"
            "  updated.push(target);\n"
            "  if (!focusId || target === String(args.focus_designator || '').toUpperCase()) { focusId = pid; focusComp = c; }\n"
            "}\n"
            "if (focusId) {\n"
            "  try { await eda.sch_SelectControl.clearSelected(); } catch (_) {}\n"
            "  try { await eda.sch_SelectControl.doSelectPrimitives([focusId]); } catch (_) {}\n"
            "  const fx = focusComp && (focusComp.getState_X ? focusComp.getState_X() : focusComp.x);\n"
            "  const fy = focusComp && (focusComp.getState_Y ? focusComp.getState_Y() : focusComp.y);\n"
            "  if (typeof fx === 'number' && typeof fy === 'number') {\n"
            "    try { await eda.dmt_EditorControl.zoomToRegion(fx - 140, fx + 140, fy + 125, fy - 85); } catch (_) { try { await eda.dmt_EditorControl.zoomToSelectedPrimitives(); } catch (_) {} }\n"
            "  } else {\n"
            "    try { await eda.dmt_EditorControl.zoomToSelectedPrimitives(); } catch (_) {}\n"
            "  }\n"
            "}\n"
            "try { await eda.sch_Document.save(); } catch (_) {}\n"
            "try { if (!args.silent && eda.sys_Message && eda.sys_Message.showToastMessage && updated.length) eda.sys_Message.showToastMessage('✅ CircuitGuard 已按您审核的方案原地修改 ' + updated.join('、') + ' 并自动保存！', 'success', 8); } catch (_) {}\n"
            "return { updated, focused: Boolean(focusId) };\n"
        )
        return _run_live_eda_js(js_code, {"updates": req.updates, "focus_designator": req.focus_designator, "silent": req.silent})
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}


@app.get("/api/captures/{filename}")
def api_get_capture(filename: str):
    safe_name = Path(filename).name
    p = Path("runs") / ".captures" / safe_name
    if not p.exists():
        raise HTTPException(status_code=404, detail="截图不存在")
    return FileResponse(p, media_type="image/jpeg")


_CHAT_GRAPH_CACHE: dict[tuple[str, float], tuple[DesignGraph, list[dict[str, Any]], str]] = {}


def _get_cached_chat_context(
    target: Optional[str], raw_schematic: Optional[dict[str, Any]]
) -> tuple[Optional[DesignGraph], list[dict[str, Any]], str]:
    """Cache parsed DesignGraph + findings + SVG by (path, mtime) so follow-up questions cost 0ms."""
    if raw_schematic:
        g = build_graph_from_raw(raw_schematic, project_path="live_eda_canvas")
        f_raw = RuleEngine().run_all(g)
        return g, attach_lcsc_recommendations([f.model_dump() for f in f_raw]), render_topology_svg(g, f_raw)
    if target:
        p = Path(target)
        if p.exists():
            mtime = p.stat().st_mtime
            if p.suffix.lower() == ".eprj3":
                eschs = list(p.parent.rglob("*.esch2"))
                if eschs:
                    mtime = max(mtime, max(e.stat().st_mtime for e in eschs))
            key = (str(p.resolve()), mtime)
            if key in _CHAT_GRAPH_CACHE:
                return _CHAT_GRAPH_CACHE[key]
            g = load_graph_from_json_file(p) if p.suffix.lower() == ".json" else load_graph_from_eprj3(p)
            f_raw = RuleEngine().run_all(g)
            item = (g, attach_lcsc_recommendations([f.model_dump() for f in f_raw]), render_topology_svg(g, f_raw))
            if len(_CHAT_GRAPH_CACHE) > 12:
                _CHAT_GRAPH_CACHE.clear()
            _CHAT_GRAPH_CACHE[key] = item
            return item
    return None, [], ""


def _resolve_siliconflow_fast_text_model() -> Optional[ModelConfig]:
    """Prefer SiliconFlow's fastest high-intelligence Qwen2.5-72B (~0.7s TTFT) for interactive Q&A."""
    cfg = ModelConfig(
        key="siliconflow-qwen-fast",
        vendor="SiliconFlow / Qwen2.5-72B",
        protocol="openai",
        model="Qwen/Qwen2.5-72B-Instruct",
        base_url="https://api.siliconflow.cn/v1",
        api_key_env="SILICONFLOW_API_KEY",
        timeout=35.0,
    )
    return cfg if cfg.is_configured() else None


def _resolve_vision_model() -> Optional[ModelConfig]:
    """Pick SiliconFlow's verified fast Qwen3-VL multimodal model first (~1.3s), then fallback."""
    candidates = [
        ModelConfig(
            key="siliconflow-qwen3-vl-30b",
            vendor="SiliconFlow / Qwen3-VL-30B",
            protocol="openai",
            model="Qwen/Qwen3-VL-30B-A3B-Instruct",
            base_url="https://api.siliconflow.cn/v1",
            api_key_env="SILICONFLOW_API_KEY",
            timeout=45.0,
        ),
        ModelConfig(
            key="siliconflow-qwen3-vl-8b",
            vendor="SiliconFlow / Qwen3-VL-8B",
            protocol="openai",
            model="Qwen/Qwen3-VL-8B-Instruct",
            base_url="https://api.siliconflow.cn/v1",
            api_key_env="SILICONFLOW_API_KEY",
            timeout=35.0,
        ),
        ModelConfig(
            key="qwen-vl-plus",
            vendor="阿里云通义千问 Vision",
            protocol="openai",
            model="qwen-vl-plus",
            base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
            api_key_env="QWEN_API_KEY",
            timeout=45.0,
        ),
    ]
    for cfg in candidates:
        if cfg.is_configured():
            return cfg
    return None


def _prepare_chat_prompts(
    req: ChatRequest,
) -> tuple[str, Optional[DesignGraph], list[dict[str, Any]], str, list[dict[str, Any]], str, str]:
    q = req.question.strip() or ("请结合这张原理图截图和当前工程审查结果，直观指出存在的问题、原因及整改建议。" if req.image_base64 else "")
    if not q:
        raise HTTPException(status_code=400, detail="请输入你的问题或先截取原理图")

    graph, findings, visual_svg = _get_cached_chat_context(req.target, req.raw_schematic)
    recommendations = [
        {
            "rule_id": f.get("rule_id"),
            "severity": f.get("severity"),
            "designator": (f.get("location") or {}).get("designator") or (f.get("location") or {}).get("net") or "-",
            "title": f.get("title"),
            "fix": (f.get("fix") or {}).get("summary") or "建议人工评估改型",
            "lcsc": f.get("lcsc"),
        }
        for f in findings[:6]
    ]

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

    sys_prompt = (
        "你是 CircuitGuard 芯盾硬件副驾驶，专注嘉立创EDA原理图审查、器件选型与打板前风控。"
        "必须严格基于以下真实电路上下文（以及用户附带的原理图截图）直接给出结论，引用真实位号（如 C1/R1/U1）、"
        "简明公式与立创基础库料号，言简意赅分条作答，严禁废话与编造。\n\n" + "\n".join(ctx_parts)
    )
    hist_text = ""
    for h in req.history[-4:]:
        role = "工程师" if h.get("role") == "user" else "芯盾"
        hist_text += f"{role}: {h.get('content', '')}\n"
    user_prompt = (f"对话上下文:\n{hist_text}\n当前问题: {q}") if hist_text else q
    return q, graph, findings, visual_svg, recommendations, sys_prompt, user_prompt


def _pick_chat_model(req: ChatRequest) -> tuple[Optional[ModelConfig], bool]:
    """Always prefer SiliconFlow's fastest models (Qwen3-VL-30B for vision, Qwen2.5-72B for text)."""
    if req.model == "__force_offline_fallback__":
        return None, False
    if req.image_base64:
        vcfg = _resolve_vision_model()
        if vcfg:
            return vcfg, True
    if req.model:
        _, models = load_models_config()
        chosen = models.get(req.model)
        if chosen and chosen.is_configured():
            return chosen, False
    sf_fast = _resolve_siliconflow_fast_text_model()
    if sf_fast:
        return sf_fast, False
    default_key, models = load_models_config()
    cfg = models.get(default_key)
    return (cfg if cfg and cfg.is_configured() else None), False


@app.post("/api/chat/stream")
def api_chat_stream(req: ChatRequest):
    """Real-time SSE streaming AI Hardware Copilot (0.7s TTFT via SiliconFlow Qwen2.5-72B / Qwen3-VL-30B)."""
    q, graph, findings, visual_svg, recommendations, sys_prompt, user_prompt = _prepare_chat_prompts(req)
    cfg, vision_used = _pick_chat_model(req)

    def _event_gen():
        model_label = f"{cfg.vendor}/{cfg.model}" if cfg else "deterministic-copilot"
        meta = {
            "type": "meta",
            "model_used": model_label,
            "vision_used": vision_used,
            "visual_svg": visual_svg,
            "recommendations": recommendations,
        }
        yield f"data: {json.dumps(meta, ensure_ascii=False)}\n\n"

        if cfg:
            try:
                adapter = ModelAdapter(cfg)
                got_any = False
                for chunk in adapter.stream_chat(
                    sys_prompt,
                    user_prompt,
                    image_base64=req.image_base64 if vision_used else None,
                ):
                    got_any = True
                    yield f"data: {json.dumps({'type': 'delta', 'text': chunk}, ensure_ascii=False)}\n\n"
                if got_any:
                    yield f"data: {json.dumps({'type': 'done'}, ensure_ascii=False)}\n\n"
                    return
            except Exception:
                pass

        # Instant deterministic fallback if offline or API error
        fb = _deterministic_chat_fallback(q, graph, findings)
        yield f"data: {json.dumps({'type': 'delta', 'text': fb}, ensure_ascii=False)}\n\n"
        yield f"data: {json.dumps({'type': 'done', 'fallback': True}, ensure_ascii=False)}\n\n"

    return StreamingResponse(_event_gen(), media_type="text/event-stream")


@app.post("/api/chat")
def api_chat(req: ChatRequest) -> dict[str, Any]:
    """Non-streaming AI Hardware Copilot Q&A (prefers fast SiliconFlow Qwen2.5-72B / Qwen3-VL-30B)."""
    q, graph, findings, visual_svg, recommendations, sys_prompt, user_prompt = _prepare_chat_prompts(req)
    cfg, vision_used = _pick_chat_model(req)

    if cfg:
        adapter = ModelAdapter(cfg)
        resp = (
            adapter.chat_vision(sys_prompt, user_prompt, req.image_base64)
            if (vision_used and req.image_base64)
            else adapter.chat(sys_prompt, user_prompt)
        )
        if resp.ok and resp.content.strip():
            return {
                "ok": True,
                "answer": resp.content.strip(),
                "model_used": f"{cfg.vendor}/{cfg.model}",
                "fallback": False,
                "vision_used": vision_used,
                "visual_svg": visual_svg,
                "recommendations": recommendations,
            }

    return {
        "ok": True,
        "answer": _deterministic_chat_fallback(q, graph, findings),
        "model_used": "deterministic-copilot",
        "fallback": True,
        "vision_used": False,
        "visual_svg": visual_svg,
        "recommendations": recommendations,
    }


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return (STATIC_DIR / "index.html").read_text(encoding="utf-8")

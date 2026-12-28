"""Local FastAPI Web Dashboard for CircuitGuard Agent."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse
from pydantic import BaseModel

from circuitguard.bench.runner import run_benchmark
from circuitguard.eda import EdaBridge, EdaBridgeError
from circuitguard.graph.model import DesignGraph
from circuitguard.graph.svg_render import render_topology_svg
from circuitguard.llm.adapter import load_models_config
from circuitguard.orchestrator import CircuitGuardOrchestrator
from circuitguard.review.rules import RuleEngine

app = FastAPI(title="CircuitGuard Agent Web Dashboard")


class RunRequest(BaseModel):
    target: str
    auto_fix: bool = False
    enable_llm: bool = False
    model: Optional[str] = None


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
    writer.writerow(["ID", "规则", "严重度", "位号", "引脚", "网络", "问题描述", "证据/计算依据", "修复建议"])
    for f in findings:
        loc = f.get("location") or {}
        ev = f.get("evidence") or {}
        fix = f.get("fix") or {}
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
        ])
    return PlainTextResponse(
        content="\ufeff" + buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{run_name}_findings.csv"'},
    )


@app.post("/api/bench")
def api_bench() -> dict[str, Any]:
    out = run_benchmark(cases_dir=Path("cases"), output_path=Path("bench/report.md"))
    return {"ok": True, "path": str(out), "markdown": out.read_text(encoding="utf-8")}


@app.post("/api/run")
def api_run(req: RunRequest) -> dict[str, Any]:
    target = Path(req.target)
    if not target.exists():
        raise HTTPException(status_code=404, detail=f"路径不存在: {req.target}")
    orch = CircuitGuardOrchestrator(model_key=req.model)
    summary = orch.run(
        target,
        auto_fix=req.auto_fix,
        dry_run=not req.auto_fix,
        enable_llm=req.enable_llm,
    )
    payload = summary.model_dump()
    # Attach compact graph stats + power rails for dashboard KPI cards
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
    payload["html_report_url"] = f"/api/runs/{run_folder}/report.html"
    payload["csv_report_url"] = f"/api/runs/{run_folder}/findings.csv"
    return payload


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<title>CircuitGuard 原理图审查与修复 Agent</title>
<style>
  body { font-family: system-ui, -apple-system, sans-serif; background: #0f172a; color: #e2e8f0; margin: 0; padding: 24px; }
  .wrap { max-width: 1180px; margin: 0 auto; }
  h1 { margin: 0 0 6px; font-size: 24px; color: #38bdf8; }
  .sub { color: #94a3b8; margin-bottom: 18px; font-size: 14px; }
  .card { background: #1e293b; border: 1px solid #334155; border-radius: 10px; padding: 16px; margin-bottom: 16px; }
  .row { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; }
  .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; margin: 12px 0; }
  .kpi { background: #0f172a; border: 1px solid #334155; border-radius: 8px; padding: 12px; }
  .kpi .num { font-size: 22px; font-weight: 700; color: #38bdf8; }
  .kpi .lbl { font-size: 12px; color: #94a3b8; }
  input, select { background: #0f172a; color: #f8fafc; border: 1px solid #475569; border-radius: 6px; padding: 8px 10px; }
  input[type=text] { flex: 1; min-width: 280px; }
  button { background: #0284c7; color: #fff; border: none; border-radius: 6px; padding: 8px 14px; cursor: pointer; font-weight: 600; }
  button.fix { background: #16a34a; }
  button.sec { background: #475569; }
  button:hover { opacity: 0.9; }
  table { width: 100%; border-collapse: collapse; margin-top: 12px; font-size: 13px; }
  th, td { border-bottom: 1px solid #334155; padding: 8px; text-align: left; }
  th { color: #94a3b8; }
  .badge { padding: 2px 8px; border-radius: 999px; font-size: 12px; font-weight: 600; }
  .致命 { background: #991b1b; color: #fecaca; }
  .错误 { background: #9a3412; color: #fed7aa; }
  .警告 { background: #854d0e; color: #fef08a; }
  .建议 { background: #1e40af; color: #bfdbfe; }
  .pill { display:inline-block; background:#0f172a; border:1px solid #334155; border-radius:999px; padding:3px 10px; margin:2px 4px 2px 0; font-size:12px; }
  a { color: #38bdf8; }
  pre { background:#0f172a; padding:12px; border-radius:8px; overflow:auto; font-size:12px; }
</style>
</head>
<body>
<div class="wrap">
  <h1>CircuitGuard 原理图审查与修复 Agent</h1>
  <div class="sub">跨芯片手册语义审查 · 16 条确定性安全规则 · 事务级原地修复与复验 · #嘉立创EDA AI生态热身赛</div>

  <div class="card" id="doctorBox">正在检测本地嘉立创EDA CLI 状态...</div>

  <div class="card">
    <div class="row">
      <select id="caseSelect" onchange="document.getElementById('targetInput').value=this.value">
        <option value="">选择内置测试工程...</option>
      </select>
      <input id="targetInput" type="text" placeholder="输入 .eprj3 工程路径或 schematic.json 路径"/>
      <select id="modelSelect" title="选择大模型厂商"><option value="">默认模型</option></select>
      <label><input type="checkbox" id="llmCheck"/> 启用 LLM 语义审查</label>
      <button onclick="runAgent(false)">仅审查</button>
      <button class="fix" onclick="runAgent(true)">审查 + 一键修复并复验</button>
      <button class="sec" onclick="runBench()">跑多模型 Benchmark</button>
    </div>
  </div>

  <div class="card" id="resultBox">请选择工程并点击“仅审查”或“一键修复并复验”。</div>
  <div class="card" id="historyBox"><b>历史运行记录：</b> 加载中...</div>
</div>
<script>
async function refreshHistory() {
  const runs = await (await fetch('/api/runs')).json();
  const hbox = document.getElementById('historyBox');
  if (!runs.length) { hbox.innerHTML = '<b>历史运行记录：</b> 暂无'; return; }
  hbox.innerHTML = '<b>历史运行记录（点击查看独立 HTML 报告）：</b><div style="margin-top:6px">' +
    runs.map(r => `<a class="pill" href="${r.html_url}" target="_blank">${r.id}</a>`).join('') + '</div>';
}
async function init() {
  const doc = await (await fetch('/api/doctor')).json();
  const dbox = document.getElementById('doctorBox');
  if (doc.ok) {
    dbox.innerHTML = `<b>EDA CLI 已就绪</b>：v${doc.version} | Bridge 连通: <b>${doc.doctor?.connected}</b> | 模式: <b>${doc.mode?.mode}</b>`;
  } else {
    dbox.innerHTML = `<b>离线模式</b>（未检测到运行中的嘉立创EDA客户端，支持原生 .eprj3 解析与离线样例）：${doc.error}`;
  }
  const cases = await (await fetch('/api/cases')).json();
  const sel = document.getElementById('caseSelect');
  cases.forEach(c => {
    const opt = document.createElement('option');
    opt.value = c.path; opt.textContent = c.name; sel.appendChild(opt);
  });
  if (cases.length) { sel.value = cases[0].path; document.getElementById('targetInput').value = cases[0].path; }
  const mdata = await (await fetch('/api/models')).json();
  const msel = document.getElementById('modelSelect');
  (mdata.models || []).forEach(m => {
    const opt = document.createElement('option');
    opt.value = m.key;
    opt.textContent = `${m.configured ? '● ' : '○ '}${m.vendor} (${m.model})`;
    msel.appendChild(opt);
  });
  refreshHistory();
}
async function runBench() {
  const rbox = document.getElementById('resultBox');
  rbox.innerHTML = '正在执行多模型 Benchmark 评测...';
  const res = await (await fetch('/api/bench', { method: 'POST' })).json();
  rbox.innerHTML = `<b>Benchmark 完成（已保存至 ${res.path}）</b><pre>${res.markdown}</pre>`;
  refreshHistory();
}
async function runAgent(autoFix) {
  const target = document.getElementById('targetInput').value.trim();
  const enableLlm = document.getElementById('llmCheck').checked;
  const model = document.getElementById('modelSelect').value || null;
  const rbox = document.getElementById('resultBox');
  rbox.innerHTML = '正在执行审查与验证，请稍候...';
  const res = await fetch('/api/run', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({ target, auto_fix: autoFix, enable_llm: enableLlm, model })
  });
  const data = await res.json();
  if (!res.ok) { rbox.innerHTML = '错误: ' + JSON.stringify(data); return; }
  const st = data.stats || {};
  let html = `<div class="kpis">
    <div class="kpi"><div class="num">${st.components ?? '-'}</div><div class="lbl">提取器件数</div></div>
    <div class="kpi"><div class="num">${st.nets ?? '-'}</div><div class="lbl">重建网络数</div></div>
    <div class="kpi"><div class="num">${data.findings.length}</div><div class="lbl">检出问题数</div></div>
    <div class="kpi"><div class="num">${data.fix_report ? data.fix_report.after_findings : '-'}</div><div class="lbl">修复后剩余问题</div></div>
  </div>`;
  html += `<div><b>模式：</b>${data.mode} | <b>模型：</b>${data.model_used} | <a href="${data.html_report_url}" target="_blank">打开独立 HTML 报告</a> | <a href="${data.csv_report_url}" target="_blank">导出审查清单 CSV</a></div>`;
  if (st.power_rails && st.power_rails.length) {
    html += '<div style="margin-top:8px"><b>电源树电压域：</b>' +
      st.power_rails.map(p => `<span class="pill">${p.name}: ${p.voltage}V (${p.pins} pins)</span>`).join('') + '</div>';
  }
  if (data.fix_report) {
    const fr = data.fix_report;
    html += `<div style="margin-top:8px;color:#4ade80"><b>修复复验：</b>问题数 ${fr.before_findings} → ${fr.after_findings} | 回滚: ${fr.rolled_back} ${fr.rollback_reason || ''}</div>`;
  }
  if (data.topology_svg) {
    html += `<div style="margin-top:12px"><b>修复前 · 电路拓扑与故障定位图：</b><div style="margin-top:6px">${data.topology_svg}</div></div>`;
  }
  if (data.after_topology_svg) {
    html += `<div style="margin-top:12px"><b style="color:#4ade80">修复后 · 二次复验拓扑图：</b><div style="margin-top:6px">${data.after_topology_svg}</div></div>`;
  }
  if (data.findings.length) {
    html += `<div style="margin-top:12px" class="row"><b>筛选严重度：</b>
      <button class="sec" onclick="filterSev('ALL')">全部 (${data.findings.length})</button>
      <button class="sec" onclick="filterSev('致命')">致命</button>
      <button class="sec" onclick="filterSev('错误')">错误</button>
      <button class="sec" onclick="filterSev('警告')">警告</button>
    </div>`;
    html += '<table id="findTable"><tr><th>ID</th><th>规则</th><th>严重度</th><th>位置</th><th>问题描述</th><th>证据 / 计算依据</th><th>自动修复</th></tr>';
    for (const f of data.findings) {
      const loc = [f.location.designator, f.location.pin, f.location.net].filter(Boolean).join('/');
      const ev = (f.evidence && (f.evidence.calculation || f.evidence.quote)) || '-';
      html += `<tr data-sev="${f.severity}"><td>${f.id}</td><td>${f.rule_id}</td><td><span class="badge ${f.severity}">${f.severity}</span></td><td>${loc}</td><td>${f.message}</td><td style="color:#94a3b8;font-size:12px">${ev}</td><td>${f.fix ? f.fix.summary : '-'}</td></tr>`;
    }
    html += '</table>';
  } else {
    html += '<p style="color:#4ade80">未发现任何电气安全问题（零误报）！</p>';
  }
  rbox.innerHTML = html;
  refreshHistory();
}
function filterSev(sev) {
  document.querySelectorAll('#findTable tr[data-sev]').forEach(tr => {
    tr.style.display = (sev === 'ALL' || tr.dataset.sev === sev) ? '' : 'none';
  });
}
init();
</script>
</body>
</html>
"""

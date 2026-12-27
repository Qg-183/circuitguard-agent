"""Local FastAPI Web Dashboard for CircuitGuard Agent."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from circuitguard.eda import EdaBridge, EdaBridgeError
from circuitguard.orchestrator import CircuitGuardOrchestrator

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


@app.get("/api/cases")
def api_cases() -> list[dict[str, str]]:
    cases_dir = Path("cases")
    if not cases_dir.exists():
        return []
    out = []
    for d in sorted(cases_dir.iterdir()):
        sch = d / "schematic.json"
        if d.is_dir() and sch.exists():
            out.append({"name": d.name, "path": str(sch)})
    return out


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
    return summary.model_dump()


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<title>CircuitGuard Agent（芯盾）— 嘉立创EDA原理图审查与修复</title>
<style>
  body { font-family: system-ui, -apple-system, sans-serif; background: #0f172a; color: #e2e8f0; margin: 0; padding: 24px; }
  .wrap { max-width: 1100px; margin: 0 auto; }
  h1 { margin: 0 0 8px; font-size: 24px; color: #38bdf8; }
  .sub { color: #94a3b8; margin-bottom: 20px; }
  .card { background: #1e293b; border: 1px solid #334155; border-radius: 10px; padding: 16px; margin-bottom: 16px; }
  .row { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; }
  input, select { background: #0f172a; color: #f8fafc; border: 1px solid #475569; border-radius: 6px; padding: 8px 10px; }
  input[type=text] { flex: 1; min-width: 300px; }
  button { background: #0284c7; color: #fff; border: none; border-radius: 6px; padding: 8px 16px; cursor: pointer; font-weight: 600; }
  button.fix { background: #16a34a; }
  button:hover { opacity: 0.9; }
  table { width: 100%; border-collapse: collapse; margin-top: 12px; font-size: 14px; }
  th, td { border-bottom: 1px solid #334155; padding: 8px; text-align: left; }
  th { color: #94a3b8; }
  .badge { padding: 2px 8px; border-radius: 999px; font-size: 12px; font-weight: 600; }
  .致命 { background: #991b1b; color: #fecaca; }
  .错误 { background: #9a3412; color: #fed7aa; }
  .警告 { background: #854d0e; color: #fef08a; }
  .建议 { background: #1e40af; color: #bfdbfe; }
</style>
</head>
<body>
<div class="wrap">
  <h1>CircuitGuard Agent（芯盾）</h1>
  <div class="sub">嘉立创EDA 跨芯片手册原理图深度审查与一键闭环修复独立 Agent · #嘉立创EDA AI生态热身赛</div>

  <div class="card" id="doctorBox">正在检测本地嘉立创EDA CLI 状态...</div>

  <div class="card">
    <div class="row">
      <select id="caseSelect" onchange="document.getElementById('targetInput').value=this.value">
        <option value="">选择内置测试工程...</option>
      </select>
      <input id="targetInput" type="text" placeholder="输入 .eprj3 工程目录或 schematic.json 路径"/>
      <label><input type="checkbox" id="llmCheck"/> 启用 LLM 语义审查</label>
      <button onclick="runAgent(false)">仅审查</button>
      <button class="fix" onclick="runAgent(true)">审查 + 一键修复并复验</button>
    </div>
  </div>

  <div class="card" id="resultBox">请选择工程并点击“仅审查”或“一键修复并复验”。</div>
</div>
<script>
async function init() {
  const doc = await (await fetch('/api/doctor')).json();
  const dbox = document.getElementById('doctorBox');
  if (doc.ok) {
    dbox.innerHTML = `<b>EDA CLI 已就绪</b>：v${doc.version} | Bridge 连通: <b>${doc.doctor?.connected}</b> | 模式: <b>${doc.mode?.mode}</b>`;
  } else {
    dbox.innerHTML = `<b>离线模式</b>（未检测到运行中的嘉立创EDA客户端，仍可审查离线测试工程）：${doc.error}`;
  }
  const cases = await (await fetch('/api/cases')).json();
  const sel = document.getElementById('caseSelect');
  cases.forEach(c => {
    const opt = document.createElement('option');
    opt.value = c.path;
    opt.textContent = c.name;
    sel.appendChild(opt);
  });
  if (cases.length) {
    sel.value = cases[0].path;
    document.getElementById('targetInput').value = cases[0].path;
  }
}
async function runAgent(autoFix) {
  const target = document.getElementById('targetInput').value.trim();
  const enableLlm = document.getElementById('llmCheck').checked;
  const rbox = document.getElementById('resultBox');
  rbox.innerHTML = '正在执行审查与验证，请稍候...';
  const res = await fetch('/api/run', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({ target, auto_fix: autoFix, enable_llm: enableLlm })
  });
  const data = await res.json();
  if (!res.ok) { rbox.innerHTML = '错误: ' + JSON.stringify(data); return; }
  let html = `<div><b>状态轨迹：</b>${data.state_trace.join(' → ')} | <b>模型：</b>${data.model_used} | <b>检出问题：</b>${data.findings.length} 项</div>`;
  if (data.fix_report) {
    const fr = data.fix_report;
    html += `<div style="margin-top:8px;color:#4ade80"><b>修复复验：</b>问题数 ${fr.before_findings} → ${fr.after_findings} | 是否回滚: ${fr.rolled_back} ${fr.rollback_reason || ''}</div>`;
  }
  if (data.findings.length) {
    html += '<table><tr><th>ID</th><th>规则</th><th>严重度</th><th>位置</th><th>问题描述</th><th>自动修复</th></tr>';
    for (const f of data.findings) {
      const loc = [f.location.designator, f.location.pin, f.location.net].filter(Boolean).join('/');
      html += `<tr><td>${f.id}</td><td>${f.rule_id}</td><td><span class="badge ${f.severity}">${f.severity}</span></td><td>${loc}</td><td>${f.message}</td><td>${f.fix ? f.fix.summary : '-'}</td></tr>`;
    }
    html += '</table>';
  } else {
    html += '<p style="color:#4ade80">未发现任何电气安全问题（零误报）！</p>';
  }
  rbox.innerHTML = html;
}
init();
</script>
</body>
</html>
"""

"""Command-line interface for CircuitGuard Agent."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from circuitguard.eda import EdaBridge, EdaBridgeError
from circuitguard.orchestrator import CircuitGuardOrchestrator

app = typer.Typer(
    name="circuitguard",
    help="CircuitGuard Agent（芯盾）— 嘉立创EDA 跨手册原理图审查与一键闭环修复独立 Agent",
    no_args_is_help=True,
)
console = Console()


@app.command()
def doctor(
    eda_path: Optional[str] = typer.Option(None, "--eda-path", help="手动指定 lceda-pro 可执行文件路径"),
) -> None:
    """检查本地嘉立创EDA专业版 CLI 连通性与核心 API 可用性。"""
    try:
        bridge = EdaBridge(executable=eda_path)
    except EdaBridgeError as exc:
        console.print(f"[red]检测失败:[/red] {exc}")
        raise typer.Exit(code=1)

    console.print(f"[green]已检测到客户端:[/green] {bridge.installation.executable} (v{bridge.installation.version})")
    doc = bridge.doctor()
    mode = bridge.mode_query()
    apis = bridge.verify_required_apis()

    table = Table(title="CircuitGuard 环境诊断")
    table.add_column("检查项")
    table.add_column("结果")
    val = doc.value if isinstance(doc.value, dict) else {}
    table.add_row("Bridge 连通 (connected)", str(val.get("connected")))
    table.add_row("版本一致 (versionMatch)", str(val.get("versionMatch")))
    table.add_row("运行模式 (mode)", str((mode.value or {}).get("mode") if isinstance(mode.value, dict) else mode.value))
    for k, ok in apis.items():
        table.add_row(f"API: {k}", "[green]OK[/green]" if ok else "[red]MISSING[/red]")
    console.print(table)


@app.command()
def review(
    target: Path = typer.Argument(..., help="本地 .eprj3 工程目录或离线测试 JSON 文件"),
    model: Optional[str] = typer.Option(None, "--model", "-m", help="models.yaml 中的模型名"),
    no_llm: bool = typer.Option(False, "--no-llm", help="仅运行确定性规则引擎（R01-R21）"),
    datasheets: Optional[Path] = typer.Option(None, "--datasheets", help="芯片手册 PDF 目录"),
    live_eda: bool = typer.Option(False, "--live-eda", help="强制通过实时 EDA 桌面会话提取（默认走毫秒级原生 .eprj3 极速通道）"),
) -> None:
    """对原理图执行双核审查（只读，不修改工程）。"""
    orch = CircuitGuardOrchestrator(model_key=model)
    summary = orch.run(
        target,
        auto_fix=False,
        dry_run=True,
        enable_llm=not no_llm,
        datasheets_dir=datasheets,
        prefer_live_eda=live_eda,
    )
    _print_summary(summary)


@app.command()
def fix(
    target: Path = typer.Argument(..., help="本地 .eprj3 工程目录或离线测试 JSON 文件"),
    auto: bool = typer.Option(False, "--auto", help="跳过确认直接执行原地修复并复验"),
    model: Optional[str] = typer.Option(None, "--model", "-m", help="models.yaml 中的模型名"),
    no_llm: bool = typer.Option(False, "--no-llm", help="仅运行确定性规则引擎（R01-R21）"),
) -> None:
    """执行事务化原地修复、自动复验（失败自动回滚）。"""
    orch = CircuitGuardOrchestrator(model_key=model)
    summary = orch.run(target, auto_fix=True, dry_run=not auto, enable_llm=not no_llm)
    _print_summary(summary)


@app.command()
def bench(
    cases_dir: Path = typer.Option(Path("cases"), "--cases", help="测试用例目录"),
    models: Optional[str] = typer.Option(None, "--models", help="逗号分隔的模型 key，留空则自动测试所有已配置模型 + 确定性基线"),
    out: Path = typer.Option(Path("bench/report.md"), "--out", help="基准报告输出路径"),
    workers: int = typer.Option(3, "--workers", "-w", help="并发评测线程数（默认 3，可提速 3x）"),
) -> None:
    """用同一版本和同一组测试工程横向评测多家模型厂商（支持并发加速）。"""
    from circuitguard.bench.runner import run_benchmark

    model_list = [m.strip() for m in models.split(",") if m.strip()] if models else None
    report_path = run_benchmark(cases_dir=cases_dir, model_keys=model_list, output_path=out, workers=workers)
    console.print(f"[green]Benchmark 完成，报告已生成:[/green] {report_path}")


@app.command()
def whatif(
    target: Path = typer.Argument(..., help="本地 .eprj3 工程或 schematic.json"),
    override: list[str] = typer.Option(..., "--override", "-o", help="电压覆盖，如 -o 12V=24 -o 5V=12"),
) -> None:
    """执行 What-If 升压/电源冲击推演，对比基线与冲击后新增的过压/过热风险。"""
    from circuitguard.review.whatif import run_whatif_analysis

    ov_map: dict[str, float] = {}
    for item in override:
        if "=" not in item:
            console.print(f"[red]格式错误:[/red] {item}（应为 NET=VOLTS，例如 12V=24）")
            raise typer.Exit(code=1)
        k, v = item.split("=", 1)
        ov_map[k.strip()] = float(v.strip().rstrip("Vv"))

    rep = run_whatif_analysis(target, ov_map)
    console.print(
        f"[bold]What-If 冲击推演:[/bold] 覆盖={ov_map} | 基线问题={rep.baseline_count} -> "
        f"冲击后={rep.stress_count} | [red]新增风险={len(rep.new_findings)}[/red]"
    )
    table = Table(title=f"新增击穿/过热风险 ({len(rep.new_findings)} 项)")
    table.add_column("规则")
    table.add_column("严重度")
    table.add_column("位置")
    table.add_column("说明")
    table.add_column("升级建议")
    for f in rep.new_findings:
        loc = "/".join(x for x in (f.location.designator, f.location.pin, f.location.net) if x)
        table.add_row(f.rule_id, f.severity.value, loc, f.message, f.fix.summary if f.fix else "需改型/降压")
    console.print(table)


@app.command()
def mcp() -> None:
    """启动 stdio MCP Server，供其他 AI Agent 宿主直接调用 CircuitGuard 审查与修复工具。"""
    from circuitguard.mcp_server import run_stdio_server

    run_stdio_server()


@app.command()
def rules() -> None:
    """列出内置的 21 条确定性电气安全规则（R01–R21）。"""
    rule_catalog = [
        ("R01", "致命/错误", "电容耐压降额不足", "陶瓷 1.5x / 钽电容 2.0x 降额校验 + 自动升级标准耐压"),
        ("R02", "致命/错误", "电阻功耗超过降额上限", "按封装额定功率 50% 降额精确计算 P=V²/R"),
        ("R03", "致命", "DC-DC/LDO 反馈分压错误", "Vout=Vfb*(1+R1/R2) 偏差 >3% 自动反算 E96 标准阻值"),
        ("R04", "致命/错误", "稳压器输入超限 / 压差不足", "Vin_max 与 LDO Vdropout 裕量核查"),
        ("R05", "错误", "I2C 总线缺少上拉电阻", "识别 SDA/SCL（排除 SPI 双模），自动补齐 4.7kΩ"),
        ("R06", "警告", "I2C 上拉阻值不合理", "校验是否在 1kΩ–20kΩ 区间"),
        ("R07", "致命", "跨电压域直连冲突", "检测 5V 驱动直连非 5V 容忍 3.3V IO 引脚"),
        ("R08", "错误", "关键控制引脚悬空", "核查 EN/NRST/BOOT/CE 等必接引脚悬空"),
        ("R09", "错误", "Type-C CC1/CC2 缺 5.1k 下拉", "核查 USB-C Sink Rd 5.1kΩ (±5%) 下拉电阻"),
        ("R10", "警告", "芯片供电缺少去耦电容", "核查 MCU/传感器 VDD 对地 0.1µF 级去耦"),
        ("R11", "致命", "LED 缺少限流电阻", "检测 LED 直连电源轨并计算推荐限流阻值"),
        ("R12", "致命", "芯片电源/地引脚未连接", "多 VDD/GND 引脚完整供电核查"),
        ("R13", "致命", "充电芯片 PROG 电流超标", "如 TP4056 I=1200/R_PROG 超 1.0A 自动修正为 1.2k"),
        ("R14", "警告", "晶振负载电容不匹配", "计算 Ceff=(C1*C2)/(C1+C2)+3pF 偏差 >25%"),
        ("R15", "致命", "CH340 5V 供电 V3 引脚误接", "5V 下 V3 误接 5V 检测（应接 0.1µF 退耦到地）"),
        ("R16", "错误", "重复器件位号", "检测原理图中重复位号防止网表/BOM 映射冲突"),
        ("R17", "致命/错误", "UART TX/RX 未交叉直连", "检测多个 TX-TX 短接或 RX-RX 悬空"),
        ("R18", "警告", "稳压器输出缺少储能电容", "核查 LDO/Buck 输出轨 ≥1µF 对地滤波电容"),
        ("R19", "警告", "单引脚命名信号网络", "捕获网络标签拼写错误导致的悬空孤立网络"),
        ("R20", "致命", "0Ω 电阻短接不同电源轨", "防止不同电压电源轨直接短路烧毁"),
        ("R21", "致命/警告", "LDO 热耗散与结温超标", "计算 Ploss=(Vin-Vout)*I 与 Tj=25+Ploss*RθJA"),
    ]
    table = Table(title="CircuitGuard 确定性规则目录（R01–R21）")
    table.add_column("ID", style="cyan")
    table.add_column("严重度")
    table.add_column("规则名称")
    table.add_column("检查与自动修复逻辑")
    for rid, sev, name, desc in rule_catalog:
        table.add_row(rid, sev, name, desc)
    console.print(table)


@app.command()
def web(
    host: str = typer.Option("127.0.0.1", "--host"),
    port: int = typer.Option(8765, "--port"),
) -> None:
    """启动本地 Web 可视化审查与一键修复面板。"""
    import uvicorn

    console.print(f"[green]启动 CircuitGuard Web 面板:[/green] http://{host}:{port}")
    uvicorn.run("circuitguard.web.app:app", host=host, port=port, reload=False)


@app.command(name="app")
def mini_app(
    host: str = typer.Option("127.0.0.1", "--host"),
    port: int = typer.Option(8765, "--port"),
    width: int = typer.Option(1060, "--width", help="小窗口宽度（像素）"),
    height: int = typer.Option(760, "--height", help="小窗口高度（像素）"),
) -> None:
    """启动本地服务并以无地址栏桌面小窗口弹出 CircuitGuard（可配合嘉立创EDA并排或内嵌使用）。"""
    import shutil
    import subprocess
    import threading
    import time
    import urllib.request
    import webbrowser
    import uvicorn

    url = f"http://{host}:{port}/?embed=1"
    health_url = f"http://{host}:{port}/api/health"

    def _open_window() -> None:
        for _ in range(30):
            try:
                with urllib.request.urlopen(health_url, timeout=1.0) as resp:
                    if resp.status == 200:
                        break
            except Exception:
                time.sleep(0.25)

        candidates = [
            shutil.which("msedge"),
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            shutil.which("chrome"),
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        ]
        browser_exe = next((c for c in candidates if c and Path(c).exists()), None)
        if browser_exe:
            subprocess.Popen(
                [browser_exe, f"--app={url}", f"--window-size={width},{height}"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            # Auto-pin mini-window on top so clicking JLCEDA canvas never hides CircuitGuard
            from circuitguard.web.app import set_circuitguard_window_topmost

            for _ in range(25):
                time.sleep(0.3)
                if set_circuitguard_window_topmost(True) > 0:
                    break
        else:
            webbrowser.open(url)

    threading.Thread(target=_open_window, daemon=True).start()
    console.print(f"[green]启动 CircuitGuard 小窗口模式:[/green] {url}")
    uvicorn.run("circuitguard.web.app:app", host=host, port=port, reload=False)


def _print_summary(summary) -> None:
    console.print(f"[bold]运行状态:[/bold] {' -> '.join(summary.state_trace)}")
    console.print(f"[bold]使用模型:[/bold] {summary.model_used}")
    for w in summary.warnings:
        console.print(f"[yellow]提示:[/yellow] {w}")

    table = Table(title=f"审查结果 ({len(summary.findings)} 项)")
    table.add_column("ID")
    table.add_column("规则")
    table.add_column("严重度")
    table.add_column("位置")
    table.add_column("说明")
    table.add_column("自动修复")
    for f in summary.findings:
        loc = "/".join(x for x in (f.location.designator, f.location.pin, f.location.net) if x)
        table.add_row(f.id, f.rule_id, f.severity.value, loc, f.message, f.fix.summary if f.fix else "-")
    console.print(table)

    if summary.fix_report:
        fr = summary.fix_report
        console.print(
            f"[bold]修复复验:[/bold] 问题数 {fr.before_findings} -> {fr.after_findings} | "
            f"回滚: {fr.rolled_back} {fr.rollback_reason}"
        )
    console.print(f"[dim]完整报告与证据: {summary.report_path}[/dim]")

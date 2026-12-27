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
    no_llm: bool = typer.Option(False, "--no-llm", help="仅运行确定性规则引擎（R01-R14）"),
    datasheets: Optional[Path] = typer.Option(None, "--datasheets", help="芯片手册 PDF 目录"),
) -> None:
    """对原理图执行双核审查（只读，不修改工程）。"""
    orch = CircuitGuardOrchestrator(model_key=model)
    summary = orch.run(target, auto_fix=False, dry_run=True, enable_llm=not no_llm, datasheets_dir=datasheets)
    _print_summary(summary)


@app.command()
def fix(
    target: Path = typer.Argument(..., help="本地 .eprj3 工程目录或离线测试 JSON 文件"),
    auto: bool = typer.Option(False, "--auto", help="跳过确认直接执行原地修复并复验"),
    model: Optional[str] = typer.Option(None, "--model", "-m", help="models.yaml 中的模型名"),
    no_llm: bool = typer.Option(False, "--no-llm", help="仅运行确定性规则引擎（R01-R14）"),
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
) -> None:
    """用同一版本和同一组测试工程横向评测多家模型厂商。"""
    from circuitguard.bench.runner import run_benchmark

    model_list = [m.strip() for m in models.split(",") if m.strip()] if models else None
    report_path = run_benchmark(cases_dir=cases_dir, model_keys=model_list, output_path=out)
    console.print(f"[green]Benchmark 完成，报告已生成:[/green] {report_path}")


@app.command()
def web(
    host: str = typer.Option("127.0.0.1", "--host"),
    port: int = typer.Option(8765, "--port"),
) -> None:
    """启动本地 Web 可视化审查与一键修复面板。"""
    import uvicorn

    console.print(f"[green]启动 CircuitGuard Web 面板:[/green] http://{host}:{port}")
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

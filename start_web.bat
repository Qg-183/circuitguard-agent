@echo off
chcp 65001 >nul
echo ============================================================
echo   CircuitGuard 原理图审查与修复 Agent - 本地 Web 工作台
echo ============================================================
cd /d "%~dp0"
if not exist ".venv\Scripts\circuitguard.exe" (
    echo [首次启动] 正在创建 Python 虚拟环境并安装依赖...
    python -m venv .venv
    .venv\Scripts\python.exe -m pip install -e ".[dev]"
)
echo [启动中] 正在打开浏览器 http://127.0.0.1:8765 ...
start "" http://127.0.0.1:8765
.venv\Scripts\circuitguard.exe web --host 127.0.0.1 --port 8765
pause

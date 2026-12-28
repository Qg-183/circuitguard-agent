@echo off
title CircuitGuard Web Workbench
cd /d "%~dp0"
echo ============================================================
echo   CircuitGuard Agent - Local Web Workbench
echo ============================================================
if not exist ".venv\Scripts\circuitguard.exe" (
    echo [Init] Creating Python virtual environment and installing...
    python -m venv .venv
    .venv\Scripts\python.exe -m pip install -e ".[dev]"
)
echo [Start] Launching http://127.0.0.1:8765 ...
start "" "http://127.0.0.1:8765"
".venv\Scripts\circuitguard.exe" web --host 127.0.0.1 --port 8765
pause
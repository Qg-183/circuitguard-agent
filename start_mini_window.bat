@echo off
cd /d "%~dp0"
echo ============================================================
echo   CircuitGuard Agent - Compact Mini-Window Launcher
echo   Tip: Also serves JLCEDA Pro embedded extension (.eext)
echo ============================================================
if exist ".venv\Scripts\circuitguard.exe" (
    ".venv\Scripts\circuitguard.exe" app --port 8765
    goto :done
)
circuitguard app --port 8765
:done
pause

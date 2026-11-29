@echo off
REM ============================================================
REM  VibeCheck - Silent Launcher (no console window)
REM ============================================================

cd /d "%~dp0"

REM Try the venv's pythonw.exe first (no console window)
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" main.py
    exit /b 0
)

REM Fallback: venv python.exe (shows console briefly)
if exist ".venv\Scripts\python.exe" (
    start "" ".venv\Scripts\python.exe" main.py
    exit /b 0
)

REM Last resort: system Python
python main.py

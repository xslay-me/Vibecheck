@echo off
REM ============================================================
REM  VibeCheck - One-Click Setup Script for Windows
REM  Creates a virtual environment and installs all dependencies.
REM ============================================================

echo.
echo  ============================
echo   VibeCheck Setup
echo  ============================
echo.

REM --- Check Python is installed and version >= 3.10 ---
python --version >nul 2>&1
if errorlevel 1 (
    echo  [ERROR] Python is not installed or not in PATH.
    echo.
    echo  Please download Python 3.10+ from:
    echo    https://www.python.org/downloads/
    echo.
    echo  During installation, check "Add Python to PATH".
    echo.
    pause
    exit /b 1
)

REM Verify minimum version 3.10
for /f "tokens=2 delims= " %%V in ('python --version 2^>^&1') do set PYVER=%%V
for /f "tokens=1,2 delims=." %%A in ("%PYVER%") do (
    if %%A LSS 3 (
        echo  [ERROR] Python %%A.%%B detected. VibeCheck requires Python 3.10+.
        echo  Download from: https://www.python.org/downloads/
        pause
        exit /b 1
    )
    if %%A EQU 3 if %%B LSS 10 (
        echo  [ERROR] Python 3.%%B detected. VibeCheck requires Python 3.10+.
        echo  Download from: https://www.python.org/downloads/
        pause
        exit /b 1
    )
)

echo  [OK] Python %PYVER% found.
echo.

REM --- Create virtual environment ---
if not exist ".venv" (
    echo  Creating virtual environment...
    python -m venv .venv
    if errorlevel 1 (
        echo  [ERROR] Failed to create virtual environment.
        pause
        exit /b 1
    )
    echo  [OK] Virtual environment created.
) else (
    echo  [OK] Virtual environment already exists.
)

echo.

REM --- Install dependencies ---
echo  Installing dependencies from requirements.txt...
.venv\Scripts\pip.exe install --upgrade pip >nul 2>&1
.venv\Scripts\pip.exe install -r requirements.txt
if errorlevel 1 (
    echo.
    echo  [ERROR] Dependency installation failed. Check the output above.
    pause
    exit /b 1
)

echo.

REM --- Copy .env.example to .env if it doesn't exist ---
if not exist ".env" (
    if exist ".env.example" (
        copy ".env.example" ".env" >nul
        echo  [OK] Created .env from .env.example
        echo       Edit .env to add your GEMINI_API_KEY (or set it via right-click menu in-app).
    )
) else (
    echo  [OK] .env already exists.
)

echo.
echo  ============================
echo   Setup Complete!
echo  ============================
echo.
echo  To run VibeCheck:
echo    Double-click run.bat
echo    - or -
echo    .venv\Scripts\python.exe main.py
echo.
pause

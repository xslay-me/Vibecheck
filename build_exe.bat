@echo off
REM ============================================================
REM  VibeCheck - Build Standalone .exe with PyInstaller
REM  Outputs to dist\VibeCheck.exe
REM ============================================================

echo.
echo  Building VibeCheck standalone executable...
echo.

cd /d "%~dp0"

REM Ensure venv exists
if not exist ".venv\Scripts\pip.exe" (
    echo  [ERROR] Virtual environment not found. Run setup.bat first.
    pause
    exit /b 1
)

REM Install PyInstaller if not already present
.venv\Scripts\pip.exe show pyinstaller >nul 2>&1
if errorlevel 1 (
    echo  Installing PyInstaller...
    .venv\Scripts\pip.exe install pyinstaller
)

echo.

.venv\Scripts\pyinstaller.exe ^
    --noconsole ^
    --onefile ^
    --add-data "Milo App Mascot;Milo App Mascot" ^
    --name "VibeCheck" ^
    --icon "Milo App Mascot\milo normal body.png" ^
    main.py

if errorlevel 1 (
    echo.
    echo  [ERROR] Build failed. Check the output above.
    pause
    exit /b 1
)

echo.
echo  ============================
echo   Build Complete!
echo  ============================
echo  Executable: dist\VibeCheck.exe
echo.
pause

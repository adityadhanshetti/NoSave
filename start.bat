@echo off
REM NOSave one-click start (Windows). Double-click this file.
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo Python 3.10+ is required. Install it from https://www.python.org/downloads/ ^(tick "Add Python to PATH"^).
  pause
  exit /b 1
)
python launcher.py %*
pause

@echo off
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  python -m invoicelens.gui
) else (
  py -3 -m invoicelens.gui
)
if errorlevel 1 pause

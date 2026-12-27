@echo off
setlocal
cd /d "%~dp0"
set "PYTHONPATH=%CD%\src"
echo Starting ForgeTwin at http://127.0.0.1:8765/app
echo Close any previous ForgeTwin servers before launching.
echo Keep this terminal window open. Press Ctrl+C to exit.
where py >nul 2>&1
if not errorlevel 1 (
  py -3 -m industrial_twin --host 127.0.0.1 --port 8765 --open-browser
) else (
  python -m industrial_twin --host 127.0.0.1 --port 8765 --open-browser
)
pause

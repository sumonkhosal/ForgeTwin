@echo off
setlocal
cd /d "%~dp0"
set "PYTHONPATH=%CD%\src;%CD%"
where py >nul 2>&1
if not errorlevel 1 (
  py -3 tools\run_ci.py
) else (
  python tools\run_ci.py
)
set "RC=%ERRORLEVEL%"
pause
exit /b %RC%

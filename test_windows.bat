@echo off
setlocal
cd /d "%~dp0"
set "PYTHONPATH=%CD%\src;%CD%"
where py >nul 2>&1
if not errorlevel 1 (
  py -3 -m pytest -q tests
) else (
  python -m pytest -q tests
)
pause

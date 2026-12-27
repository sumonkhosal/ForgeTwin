@echo off
cd /d "%~dp0"
where py >nul 2>&1
if not errorlevel 1 (
  py -3 CHECK_FACTORY_BOOTSTRAP.py
) else (
  python CHECK_FACTORY_BOOTSTRAP.py
)
pause

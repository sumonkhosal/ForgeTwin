@echo off
setlocal
cd /d "%~dp0"
set "PYTHONPATH=%CD%\src"
echo Checking packaged scenarios offline...
where py >nul 2>&1
if not errorlevel 1 (
  py -3 tools\self_check_v300.py
) else (
  python tools\self_check_v300.py
)
if errorlevel 1 (
 echo Check FAILED. Do not rely on this installation.
) else (
 echo Check PASSED. This validates simulation examples only, not physical hardware.
)
pause

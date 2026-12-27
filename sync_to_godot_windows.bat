@echo off
setlocal
cd /d "%~dp0"
set "PYTHONPATH=%CD%\src"
py -3 tools\cad_godot_pipeline.py --targets godot-sync --validate-collisions
if errorlevel 1 python tools\cad_godot_pipeline.py --targets godot-sync --validate-collisions
pause

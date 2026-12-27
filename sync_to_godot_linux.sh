#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")"
export PYTHONPATH="$(pwd)/src"
python3 tools/cad_godot_pipeline.py --targets godot-sync --validate-collisions "$@"

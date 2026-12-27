#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")"
export PYTHONPATH="$(pwd)/src"
echo 'Starting ForgeTwin at http://127.0.0.1:8765/app'
exec python3 -m industrial_twin --host 127.0.0.1 --port 8765 --open-browser "$@"

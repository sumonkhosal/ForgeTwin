#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")"
export PYTHONPATH="$(pwd)/src:$(pwd)"
exec python3 -m pytest -q tests "$@"

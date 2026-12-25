#!/bin/sh
# nspemu tests: builds the core, then runs the checks and the live-pacing + UI smoke test.
# Usage: tests/run.sh [determinism|stub|platform|timing|app ...]
#   NSPEMU_APP=/path/to/app.lua tests/run.sh app     also runs a real app (skipped when unset)
set -e
cd "$(dirname "$0")/.."
make -C core
/usr/bin/python3 tests/test_nspemu.py "$@"
if [ $# -eq 0 ]; then
  /usr/bin/python3 tests/smoke_live_ui.py
fi

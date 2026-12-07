#!/usr/bin/env bash
# Runs every test: toolkit (90), operator (4), console backend (pytest) and Playwright smoke tests.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WS="$ROOT/workspace/Podcast_Brain_Workspace"
fail=0
echo "== toolkit";  (cd "$WS" && python3 -m unittest discover -s toolkit/tests 2>&1 | tail -3) || fail=1
echo "== operator"; (cd "$WS" && python3 -m unittest discover -s operator -p "test_*.py" 2>&1 | tail -3) || fail=1
echo "== backend";  (cd "$ROOT/backend" && "$ROOT/.venv/bin/python" -m pytest -q 2>&1 | tail -2) || fail=1
echo "== smoke";    (cd "$ROOT/frontend" && set -o pipefail; npm run build >/dev/null 2>&1 || { echo "frontend build failed"; exit 1; }; npx playwright test --reporter=line --trace off 2>&1 | tail -4) || fail=1
exit $fail

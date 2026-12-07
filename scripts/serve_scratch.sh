#!/usr/bin/env bash
# Serves the console on a throwaway copy of the workspace (used by the Playwright smoke tests).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PORT="${1:-8766}"
SCRATCH="$(mktemp -d)/Podcast_Brain_Workspace"
cp -R "$ROOT/workspace/Podcast_Brain_Workspace" "$SCRATCH"
export PB_WORKSPACE="$SCRATCH"
cd "$ROOT/backend"
exec "$ROOT/.venv/bin/uvicorn" app.main:app --host 127.0.0.1 --port "$PORT"

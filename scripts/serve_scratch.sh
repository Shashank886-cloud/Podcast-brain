#!/usr/bin/env bash
# Serves the console on a throwaway copy of the workspace (used by the Playwright smoke tests).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PORT="${1:-8766}"
SCRATCH="$(mktemp -d)/Podcast_Brain_Workspace"
cp -R "$ROOT/workspace/Podcast_Brain_Workspace" "$SCRATCH"
export PB_WORKSPACE="$SCRATCH"
export PB_DOWNLOAD_STAGING="$(dirname "$SCRATCH")/staging"
# a stand-in for Google Drive on the next port, so import tests never touch the real Drive
MOCK_PORT=$((PORT + 1))
"$ROOT/.venv/bin/python" "$ROOT/backend/tests/mock_drive.py" "$MOCK_PORT" &
trap 'kill $! 2>/dev/null' EXIT
export PB_DRIVE_BASE="http://127.0.0.1:$MOCK_PORT"
# a stand-in for Claude Code, so browser tests never use a real Claude plan
export PB_CLAUDE_BIN="$ROOT/backend/tests/fake_claude.py"
export FAKE_CLAUDE_LOG="$(dirname "$SCRATCH")/fake_claude_calls.jsonl"
export PB_RUNS_DIR="$(dirname "$SCRATCH")/runs"
export PB_SETTINGS="$(dirname "$SCRATCH")/settings.json"
export PB_AUTO_TICK=1
# a stand-in for Whisper, so browser tests never download a speech model
export PB_TRANSCRIBE_ENGINE=faster
export PB_TRANSCRIBE_WORKER="$ROOT/backend/tests/fake_whisper.py"
unset ANTHROPIC_API_KEY
cd "$ROOT/backend"
"$ROOT/.venv/bin/uvicorn" app.main:app --host 127.0.0.1 --port "$PORT"

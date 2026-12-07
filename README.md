# Podcast Brain Operator Console

A local, read-only console over the Podcast Brain workspace (Milestone 1).

- `./start`: sets everything up on first run, then opens the console at http://127.0.0.1:8765
- `scripts/test_all.sh`: toolkit tests, operator tests, console backend tests (pytest, on a scratch copy) and Playwright smoke tests (on a scratch copy)
- `workspace/Podcast_Brain_Workspace/`: the system of record, unzipped from `Podcast_Brain_Workspace_W0039.zip`. The console never writes to it in Milestone 1.
- `backend/`: FastAPI. Reads the workspace and runs the toolkit's own `validate_eid.py` and `operator_kit.py status` into temporary folders.
- `frontend/`: React, TypeScript, Vite, Tailwind, TanStack Query. Fonts are bundled (Manrope, Inter, Geist Mono, Noto Sans Devanagari, Noto Sans); nothing loads from the internet.
- `backend/tests/protected_baseline.sha256`: checksums of `toolkit/`, `operator/`, `docs/` and `Prototype Project Kit/` taken from the original zip; a test fails if any of them change.

A plain-English guide for the editor comes in Milestone 3.

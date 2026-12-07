# Developer notes

- `./start`: sets up on first run (Python venv, npm packages, interface build), then serves http://127.0.0.1:8765. `PB_PORT` changes the port, `PB_WORKSPACE` points at another workspace folder, `PB_EDITOR_NAME` sets the name written into approvals.
- `scripts/test_all.sh`: toolkit tests, operator tests, backend pytest (on a scratch copy) and Playwright (on a scratch copy served by `scripts/serve_scratch.sh`).
- `backend/`: FastAPI. Reads the workspace; runs the toolkit's own `validate_eid.py`, `workspace.py` and `operator_kit.py` through subprocess. `app/actions.py` holds the only writes (preview, then confirm: candidate → validate `--previous` → reserve → check-ids → snapshot → close → report → decision log → checkpoint). `app/search.py` is the read-only search.
- `frontend/`: React 19, TypeScript, Vite, Tailwind v4, TanStack Query. Fonts are bundled; nothing loads from the internet.
- `backend/tests/protected_baseline.sha256`: checksums of `toolkit/`, `operator/`, `docs/` and `Prototype Project Kit/` from the original zip; a test fails if any of them change.
- The workspace (`workspace/`) is never committed to git.

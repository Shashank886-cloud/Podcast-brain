# Notes for Claude

- Working on the clip thumbnail bot (`backend/app/clip_covers*`, `frontend/src/pages/ClipCovers.tsx`, the AI-picture
  parts of `backend/app/tools.py`)? Read `docs/clip-covers-handover.md` first: it lists the rules so far and why. The editor refining the bot has full authority to change them.
- `docs/DEVELOPERS.md` covers the rest of the app.
- Test on a scratch workspace (`PB_WORKSPACE`, `PB_SETTINGS`, `PB_TOOLS`) and another port, never the live console on 8765.

# Notes for Claude

- Working on the clip thumbnail bot (`backend/app/clip_covers*`, `frontend/src/pages/ClipCovers.tsx`, the AI-picture
  parts of `backend/app/tools.py`)? Read `docs/clip-covers-handover.md` first: it lists the rules so far and why. The editor refining the bot has full authority to change them.
- YouTube thumbnails follow the designer's master prompt, word for word in `backend/app/clip_covers_master_prompt.md`. Its most
  important rule also binds you: change only what was asked, never redesign a thumbnail for a small request.
- The words on a thumbnail follow Shashank's own text prompt, word for word in `backend/app/clip_covers_text_prompt.md`: the clip's feeling first.
- Working on the Carousel Engine (`backend/app/carousels*`)? Read the docstring of `carousels.py` and `carousels_rules.md` first.
- Working on the Reels Cutter (`backend/app/reels_cutter*`)? Read the docstrings of `reels_cutter.py` and `reels_cutter_prompts.py` first. Its cuts are raw: no titles, music or b-roll.
- `docs/DEVELOPERS.md` covers the rest of the app.
- Test on a scratch workspace (`PB_WORKSPACE`, `PB_SETTINGS`, `PB_TOOLS`) and another port, never the live console on 8765.

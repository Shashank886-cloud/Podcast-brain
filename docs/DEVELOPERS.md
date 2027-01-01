# Developer notes

- `./start`: sets up on first run (Python venv, npm packages, interface build), then serves http://127.0.0.1:8765. `PB_PORT` changes the port, `PB_WORKSPACE` points at another workspace folder, `PB_EDITOR_NAME` sets the name written into approvals.
- `scripts/test_all.sh`: toolkit tests, operator tests, backend pytest (on a scratch copy) and Playwright (on a scratch copy served by `scripts/serve_scratch.sh`).
- `backend/`: FastAPI. Reads the workspace; runs the toolkit's own `validate_eid.py`, `workspace.py` and `operator_kit.py` through subprocess. `app/actions.py` holds the only writes (preview, then confirm: candidate → validate `--previous` → reserve → check-ids → snapshot → close → report → decision log → checkpoint). `app/search.py` is the read-only search.
- `frontend/`: React 19, TypeScript, Vite, Tailwind v4, TanStack Query. Fonts are bundled; nothing loads from the internet.
- `backend/tests/protected_baseline.sha256`: checksums of `toolkit/`, `operator/`, `docs/` and `Prototype Project Kit/` from the original zip; a test fails if any of them change.
- The workspace (`workspace/`) is never committed to git.
- `app/transcribe.py` + `app/transcribe_worker.py`: automatic transcription (version 2). One job at a time in a separate process; the worker prints JSON progress lines. Engine: MLX Whisper on Apple Silicon, faster-whisper elsewhere (`backend/requirements-transcribe.txt`, installed by `./start`; `PB_SKIP_TRANSCRIBE_SETUP=1` skips it). Language `hi` plus a Devanagari-Hinglish style prompt and the editor's names from Settings. The transcript is saved through `drive._check_and_store` with a `transcription` block in its `.import.json`; the TI package then names it as Pathway A3 machine output. `PB_TRANSCRIBE_ENGINE` forces an engine; `PB_TRANSCRIBE_WORKER` swaps the worker (tests use `tests/fake_whisper.py`).
- `app/gpu.py`: NVIDIA card on Windows. `whisper()` loads faster-whisper on CUDA (`int8_float16`, libraries from `backend/requirements-gpu.txt`, installed by `start.ps1` when `nvidia-smi` exists); `h264()` gives FFmpeg `h264_nvenc` arguments after a real test encode. Both fall back to the processor. `PB_GPU=off` disables it. FFmpeg 8.1+ needs NVIDIA driver 610+ for NVENC; with an older driver use FFmpeg 8.0.1.
- `app/crossep.py`: compilations across episodes. State in `Podcast Brain/Cross-episode Compilations/compilations.json`; per-job Claude folders under `work/`. Claude only names segment-ID ranges; `resolve()` turns them into times from each dossier (`timing.Timeline`), `check_plan()` sends problems back to Claude up to twice. The cut is FFmpeg run by the console (clips → concat → ASS captions + title card + name tags + ducked music), no agent script. Same `claude -p` / relay mode as episode tasks. Single-episode COMPILATION is off: discovery is told not to recommend it, the shortlist refuses it, the planner never develops it (`plan.SINGLE_EPISODE_OFF`).
- `installer/`: the team's copies (2 Windows PCs, no GitHub). `build.py` makes the setup file `Install Podcast Brain.cmd`; `install.ps1` is what it runs. An update for installed copies: on Shashank's PC, on an up-to-date main with the pages built, `python installer/build.py --out DIR --update --key "C:\Users\DELL\Podcast Brain\update-key\podcast-brain-update-key.pem" --note "What is new"` (needs `cryptography` and `pillow`), then the zip goes into the Drive folder of `updates.json`, and only when Shashank says so: every copy offers it within an hour. The private key never leaves that PC. `app/updates.py` finds, checks and starts updates; it is off without `installed.json`, so on Shashank's PC and the Mac. An update carries only the app: a change to flow-mcp or the workspace kit needs a new setup file. `.github/workflows/installer.yml` tests all of it on a fresh Windows.

## The Reels Cutter

Menu item **Reels Cutter** (`frontend/src/pages/ReelsCutter.tsx`): a Google Drive link or an episode in, its strongest moments with text for the start, and raw vertical cuts (1080x1920) of what the team picks, for a person to edit. Nothing here writes to an episode; everything is in `Podcast Brain/Reels Cutter/`.

- `reels_cutter.py`: the two queues (reading and cutting, each with its own Stop), the moments, changes, captions, saved reels. Claude copies the first and last words of every piece from the transcript; `check_moments` finds them there and refuses a moment whose words aren't said.
- `reels_cutter_prompts.py`: what Claude is asked. The reel playbook decides what makes a moment, the carousels' rules what makes a text strong (rules 14 to 19 are read from `carousels_rules.md` itself), `STRUCTURE` who opens, `CUT` where a piece may start and end.
- `reels_cutter_video.py`: cutting. The crop follows the face in every camera shot, the picture goes back and forth between the whole screen and a band with black above and below it (where captions stand, as in the show's own reels), a join in the same camera is hidden by that change or by a shot of the host listening, and the picture stays a moment after the last word. Speech that is neither Hindi nor English is captioned in English (`CAPTIONS` in the prompts), with a short Hinglish text under it (`cut.screen`).
- The window follows somebody who moves within a shot (`follow`), the last picture is never another camera (`ending`), and a long silence in the first seconds is cut out (`no_dead_start`, measured in the sound: Whisper stretches words over pauses).
- The transcript is made in the language spoken in each piece (`--language auto`), because an English guest heard as Hindi comes out as nonsense. Whisper calls Hinglish English too and then translates it, so a piece that may be English is heard both ways and the better fit is kept (`in_its_language`). An episode's transcript has times for whole lines only. The words around each piece are then listened to once more when it is cut (`_exact`).
- What it learned stays on this computer: `shared.py` doesn't carry it yet.

## The Carousel Engine

Menu item **Carousel Engine** (`frontend/src/pages/Carousels.tsx`): a YouTube or Google Drive link in, every strong topic with the directions it could take, and Instagram carousels kept by guest.

| File in `backend/app` | What it does |
| --- | --- |
| `carousels.py` | State, one job at a time, topics, slides, checks, versions, saving by guest. Its docstring has the rules and why. |
| `carousels_prompts.py`, `carousels_rules.md` | What Claude is asked, and how the show writes carousels (read by Claude every time). |
| `carousels_draw.py` | Draws the slides as one long strip. `THINGS` is the list of drawings a topic can use. |
| `carousels_pictures.py` | Stills of the host and the guest, and that two people on a slide face each other. |
| `carousels_youtube.py`, `.js` | Its own muted Chrome window on a YouTube video: transcript and stills. When YouTube changes its page, the `.js` is what to fix. |
| `carousels_compile.py` | Compilation carousels: one carousel from several podcasts (page `CarouselCompilations.tsx`, tests `test_carousels_compile.py`). Its own steps and drawing; the queue, versions and Edit text are those of `carousels.py`. |
| `carousels_setup.py` | What a new computer still needs. YouTube is never opened before somebody pressed Allow. |

Learning (`clip_covers_learning.Book`) and Stop (`stopping.py`, one per kind) are shared with Clip covers, each with its own record.
Rules that hold: a quote or list item that isn't in the transcript never gets through (`check_topics`, `check_slides`); nothing is made before a person picked a topic and a direction; a new direction is shown as text before anything is drawn.
Tests: `test_carousels.py` (canned Claude) and `test_carousels_youtube.py` (a real Chrome on a stand-in page).

## One shared Podcast Brain (`app/shared.py`)
The team's computers share carousels, what was learned, named guests' photos and finished thumbnails through a private Google Drive folder ("Podcast Brain shared", Google Drive for desktop). Off until Connect in Settings. Design: `docs/superpowers/specs/2026-12-31-shared-podcast-brain-design.md`. Tests: `test_shared.py` (three made-up computers). When you add to it:
- a new field on a carousel, video or compilation is shared by itself, unless it is in `LOCAL`; a new FILE in `work/<id>/` is shared only when `files()` names it and `ok` allows it;
- take something off a list only through a Delete that calls `shared.gone`; without that it comes back;
- change what a record looks like only together with `FORMAT`, and update all computers before they meet.

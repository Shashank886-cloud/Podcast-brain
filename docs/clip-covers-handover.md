# Clip covers: handover for whoever refines the thumbnail bot

Read this before changing anything under `backend/app/clip_covers*`, `frontend/src/pages/ClipCovers.tsx` or the
AI-picture parts of `backend/app/tools.py`. It holds every decision Shashank (the show's producer) made while the bot
was built, with the reason, so nobody undoes one by accident.

**Who decides now:** the editor refining the bot has full authority over it (Shashank, 2026-12-16: "bypass my review,
give him autonomy"). He can change any rule below, the layouts, fonts, colours, prompts and code, and merge, without
asking Shashank first. When a rule changes, update it here with the new reason, so the next person keeps it. Where this file and
`docs/superpowers/specs/2026-12-15-clip-covers-design.md` disagree, this file is newer and wins.

The show: a podcast whose host is always **Himeesh Madaan**; the guest changes per episode. The bot makes the
**YouTube thumbnails** (1280 × 720) and **Instagram reel covers** (1080 × 1920) for clips cut from episodes.

## What it does, step by step

`clip_covers.make(cid)` runs these in order (one clip at a time, in a background thread):

1. **Transcribe** the clip locally with the existing Whisper worker (`transcribe.py`). Speed depends on the machine: about
   3 minutes per minute of clip on the low-power Intel test Mac it was built on (i5, 8 GB); much faster on a modern one.
2. **Tag photos** (`tag_photos`): Claude looks at each new photo in `Clip Covers/People Photos/<Name>/` once and
   records the person, expression, angle, which side of the picture they face, and whether they're talking or
   listening. Cached in the state file by the photo's fingerprint.
3. **Plan** (`_plan`, prompt `PLAN_PROMPT`, guide `clip_covers_guide.md`): Claude reads the transcript and returns the
   mood, the topic ("pillar"), the line that carries the clip, 3 picture ideas, and 3 options (hook, payoff word,
   photos). `hook_problem` checks every hook; problems go back to Claude once.
4. **Pictures** (`find_backdrop` → `_scene_pictures` → `_vet`): one AI picture per idea (Cloudflare, then the backups);
   Claude checks each picture (`VET_PROMPT`) and anything that fails is deleted. Each idea gets a second try.
5. **Draw** (`render`, `_render_youtube`, `_render_instagram`) and **check** (`render_checked`: the text checklist and
   the phone test). A hook too small to read on a phone is rewritten shorter by Claude once (`_fit_phones`,
   `SHORTEN_PROMPT`); the new words are kept only if they pass. Drafts on the page are half size, for speed; **Pick this cover** (`pick`, `save_4k`) saves both formats in 4K.

State lives in `Podcast Brain/Clip Covers/covers.json` in the workspace. Nothing is written into episode folders.

## The rules (Shashank's decisions so far; the editor can change them)

| Rule | Why / where it's enforced |
|---|---|
| Guest always on the **left**, Himeesh always on the **right**, on both formats | His rule. `_people`, `YT_SPOTS`, `LAYOUT_SPOTS` |
| **Faces the same size** | "kabhi koi bada chotaa nahi hona chahiye". Measured eyes-to-mouth with the bundled YuNet face finder (`face_box`), not loose face boxes |
| They **look at each other**; guest mid-sentence, Himeesh listening | "must feel like they are talking". Tag `facing` + `talking`; a photo facing the wrong way is mirrored |
| **Expressions match the emotion**; no smiles on serious, emotional, shocking or controversial clips | `WRONG_FOR`; a smiling pick on such a clip is sent back |
| Every option uses **different photos** of both people and a **different picture idea** | `_fresh`, `_option_from` |
| Hook: **4 words at most**, makes people curious, **English only** (no Hinglish) | `MAX_WORDS`, `HINDI_WORDS`, `hook_problem`. Only from what was actually said: it can ask or tease, never claim |
| **One huge payoff word** on YouTube, in the topic colour | He chose mockup "A". Claude picks the single word (`accent`) |
| **Topic colours**: relationships crimson, money emerald, mindset/psychology sapphire, everything else the book's yellow | `PILLARS`. Deep, rich shades, never bright |
| **Brand "Blueprint"**, from Himeesh's book *The Manifestation Blueprint*: black, yellow `#F0C02F`, the **HM logo** (redrawn in code, `hm_mark`) | He approved the redraw |
| YouTube always uses **Oswald** (tall, narrow); Instagram words use the picker's font, default **Inter Black** | His choices |
| YouTube layout follows the main channel's "I became a STAR by accident" thumbnail: faces big at the edges, words centred, picture in a slanted panel behind the payoff word, thin yellow frame, "Ft. Guest" bottom left on a yellow line, HM bottom centre; bottom right kept clear for YouTube's time stamp | `_render_youtube`, `_slanted_picture`, `_draw_stack` |
| **Text checklist** on every cover: leading, alignment, contrast ≥ 4.5:1, hierarchy (payoff ≥ 1.5× the rest), tracking, and a **phone test** at the smallest size shown | `render_checked`, `_mobile`, `MIN_CONTRAST`. Contrast is fixed by darkening only a thin halo round the letters, so the picture still shows |
| **Real people are never AI-made.** Himeesh, guests and famous people come only from photo folders | Hard rule. `PICTURE_STYLE` says "no recognisable real person"; famous people use `People Photos/<Name>/` or a freely licensed stand-in |
| AI pictures are **clear and sharp**: under 1000 px a side is dropped (`AI_MIN_SIDE`); Claude rejects soft, glitchy, watermarked pictures or made-up text | He called a soft one "blurry". Better a black panel than a bad picture |
| Picture ideas come from a **quoted line** of the clip, show the stakes, and avoid clichés (hourglass, clock, light bulb, chess piece, road sign) | An unrelated hourglass was "not relevant". He liked ideas showing an anonymous person alone in the exact moment described |
| **Clean cut-outs**: no chair, wall or studio colour in hair or clothes | MODNet portrait matting (`_matte`), `_clean_matte`, `_key_wall` (only for one clear green/teal/blue backdrop, see `_wall_hue`), `_decontaminate`, `_despill`. Bump `CUTOUT_VERSION` when the cut-out changes |
| Instagram: important things inside the middle 3:4 that the profile grid shows | `SAFE_TOP`, `SAFE_BOTTOM` |
| Clips can come from a **Google Drive link** (one clip or a shared folder) pasted on the page (`clip_drive.py`, reusing the episode importer's download). Files already brought in are skipped by Drive id, and a clip whose content is already on the page is deleted after download | Shashank, 2026-12-16: "for new clips there will be a column to add google drive link right?" |
| Each clip is for a **Reel cover**, a **YouTube thumbnail** or **Both** (`MAKES`, `formats_of`, `set_makes`); only that format is drawn, checked and saved. New clips take the page's choice (`settings.makes`, default Both) | Shashank, 2026-12-16: "there should be a toggle for reel cover and yt thumbnail which i can choose before uploading" |
| Every saved cover is 4K: Instagram 2160 × 3840, YouTube 3840 × 2160, as JPEG under 2 MB | Shashank, 2026-12-16: "all images should be in 4K". A 4K thumbnail is about 0.8 MB, well under YouTube's 2 MB limit |

## Picture makers (Settings → Connected tools)

- **Cloudflare AI pictures (free)**: FLUX.1 schnell, free daily allowance. Paste a Workers AI API token. If the token
  can't look up its account (a "Workers AI" template token can't), paste `AccountID:token`, or the Account ID can be
  stored as `account` next to the key in `data/tools.json`. The model refuses a `seed` field. About 5 s a picture.
- **Pollinations (free backup)**: off by default; 768 px and watermarked, so the size rule rejects it anyway.
- **Google Imagen**: paid, about $0.04 a picture, with a monthly limit.
- Free stock (Wikimedia Commons etc.) is the last fallback, always checked by Claude.
- Google Flow has no API, so it can't be connected.

## Open questions (for the editor to decide)

1. The picture panel is small and mostly hidden by the payoff word.
2. Should the Instagram cover follow the newer YouTube look (Oswald, huge payoff word, picture)?
3. Faces come from video stills and look soft; a proper photo set of Himeesh (some listening, some serious) and of each
   guest is needed. Himeesh's photos repeat across clips.
4. Hook wording can read oddly ("The live I regret").

## Installing on another computer

The bot was built and tested on one Mac, but it will run on a different computer. Nothing in the code depends on that
Mac. On the new one:

- Set up Podcast Brain as usual (`docs/DEVELOPERS.md`): Python venv, `ffmpeg`/`ffprobe`, faster-whisper, and the
  `claude` CLI signed in to a Claude plan (the bot plans covers and tags photos through it).
- Fonts (Oswald, Inter, Manrope) and the HM logo ship in the repo, nothing to install.
- On the Clip covers page, press **Download it** once to fetch the cut-out model (it isn't in the repo).
- Settings → Connected tools: paste the Cloudflare token (and Account ID if its test asks). Keys never travel with the
  repo; the one used in testing stays on the test Mac.
- Add photos of Himeesh and guests to `Clip Covers/People Photos/<Name>/`; the test photos stayed on the test Mac.
- The target is a newer Apple-silicon Mac. Build a fresh `.venv` there (never copy the Intel one) and install ffmpeg
  for Apple silicon (e.g. `brew install ffmpeg`); faster-whisper and onnxruntime install native arm64 wheels.
- Timings in this guide were measured on the slow test Mac; expect a modern machine to be several times faster.

## How to work on it safely

- **Never touch the live console** (port 8765) or the live workspace while testing. Use a scratch workspace:
  `PB_WORKSPACE=<scratch>/ws PB_SETTINGS=<scratch>/settings.json PB_TOOLS=<scratch>/tools.json`, and a different port
  for a test console. Don't run anything that triggers `crossep.recover()` against the live workspace.
- **No tests, restarts or heavy jobs while a compilation cut (ffmpeg) is running** on the machine; check first.
- Run only the relevant test files: `.venv/bin/python -m pytest backend/tests/test_clip_covers.py backend/tests/test_tools.py -q`
  (about 60 tests). The full suite is slow on low-power machines.
- After changing `ClipCovers.tsx`, run `npx tsc -b` and `npm run build` in `frontend/`.
- Keys are pasted by a person in Settings; never write keys into code, logs or commits.
- Two things stay fixed whoever is deciding, because they protect people rather than the design: never put AI-made
  likenesses of real people (Himeesh, guests, famous people) on a cover, and never test on the live console or write keys
  into code. Everything else is the editor's call.
- When the editor changes a rule, update the table above with the new rule and his reason.

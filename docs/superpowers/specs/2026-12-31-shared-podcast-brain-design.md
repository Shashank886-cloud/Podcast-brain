# One shared Podcast Brain for three computers

Shashank, 2026-12-31: "everything that [Sakshi] does, [Swaroop] does, or I do ... it appears in all three of us". Plan agreed the same day (project thread).

## Approaches
- **A private folder in the office Google Drive, through Google Drive for desktop (chosen).** No new bill, no key on each computer, and the team has it already.
- A small online store (Cloudflare R2). Faster and simpler to reason about, but a new account and a secret key on every computer.
- Shashank's PC as the server: dropped on 2026-12-29, it has to be on for the others to work.

## What is shared
Carousel Engine: videos with their topics, words and pictures, compilations, carousels with every version. What was learned (Carousel Engine and Clip covers).
Photos of the host and of named guests. Finished thumbnails, to look at and download.

Never: sign-ins, keys, settings, `work/YouTube window` (a signed-in Chrome profile), source videos. Not yet: episodes and reels, whose numbers each computer hands out itself.

## How (backend/app/shared.py)
- Every computer keeps working on its own files. In the shared folder it writes only `computers/<its id>/`, so Drive never sees two writers on one file.
- `records-<kind>.json`: everything it knows, one record per thing: `{v, at, by, gone, data, files}`. `files/`: the pictures, named by their SHA-256, never changed.
- `v` counts the changes per computer (a vector clock). Newer: taken. Both changed: joined by the same rule on every computer, so all end up with the same thing.
  A carousel keeps both people's versions; the later one is shown.
- A thing is gone only when somebody pressed Delete (`shared.gone`), never because it is missing: an unreadable or empty file must not empty three computers.
  A change made elsewhere at the same time wins over a delete. What was deleted can be brought back for 30 days.
- A record is only taken when all its files are here, whole (SHA-256), and never while that carousel is being worked on.
- Off until somebody presses Connect (Settings). The connection and what was last seen are in `data/shared.json`, on this computer.

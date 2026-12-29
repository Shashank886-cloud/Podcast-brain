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

**Newest change (2026-12-28):** the feeling comes first, and the editor chooses. Podcast Brain writes a menu of texts for a clip, draws mockups of
the ones that are ticked, and finishes up to three of those. See "The menu of texts" below.

**2026-12-28, later that day:** three rules from Shashank's look at the first finished thumbnails: the viewer is at stake, pictures of what everybody
knows, and "Two photos" only for a change. See "Three rules from the first finished ones" below.

**2026-12-24:** the subject comes first. After a voice note from the podcast team's head and a day of research, a
thumbnail has to show what the clip is really about, and a "stranger" looks at each finished one. See "What a thumbnail has to do" below.

**2026-12-22:** the designer's master prompt for YouTube thumbnails, which Shashank sent word for word. It is
kept whole in `backend/app/clip_covers_master_prompt.md`, Claude reads it with every plan and every change, and the YouTube
thumbnail was rebuilt to it. The section "The designer's master prompt" below says how each part is done.

**Since 2026-12-23** a YouTube thumbnail has one of three **templates** (`clip_covers_templates.py`): the one from the master prompt, "One
quote" and "Full picture". See "The templates" below.

## What it does, step by step

`clip_covers.make(cid)` runs these in order (one clip at a time, in a background thread). While it works, the page shows how
far the whole job is and how long is left (`clip_covers_progress.py`; Shashank, 2026-12-23: "can you check how much longer it
would take?"). The transcriber reports how far into the clip it is, so that step is measured as it goes; the other steps go by
how long they took for the last 5 clips on that computer (`pace` in the state file). A new step needs its name in `_make`'s
list and a first guess in `FIRST`.

1. **Transcribe** the clip locally with the existing Whisper worker (`transcribe.py`). Speed depends on the machine: about
   3 minutes per minute of clip on the low-power Intel test Mac it was built on (i5, 8 GB); much faster on a modern one.
2. **Take stills** (`clip_covers_stills.take`, once per clip), so nobody has to add photos (Shashank, 2026-12-22: "can't it
   take screenshots from the uploaded clips?"). It goes through the clip's key frames, finds the faces and groups them by
   person. The group that looks like Himeesh's remembered face is him; the largest other one is the guest. It keeps about 12
   of each: from the conversation only (a promo at the end has other clothes and another room), large, sharp, the whole head,
   different from each other. They go to `People Photos/<Name>/From clips/`. Also when the team gave photos of them (2026-12-29).
   - **Faces are remembered** in `Clip Covers/Faces/<Name>.json`: signatures of 128 numbers from OpenCV's SFace, no
     pictures. They stay on that computer and never go in the code: **the repository is public**. Every photo filed under a
     name teaches that face too. Deleting the file forgets it. In three episodes, with other glasses, clothes and light,
     Himeesh scored 0.57 and up and everyone else under 0.4; in between (`OTHER` to `SAME`) a face is used for nobody.
   - **The guest's name** comes from the clip's Guest field, else a face from an earlier clip, else the file name or what is
     said (Claude, never a guess). If it isn't there, the page asks for it and the covers leave "Ft. ..." off until then.
   - **A still only goes with the same guest** (`fits_clip`), so clothes and studio match on both sides. Photos someone added
     go anywhere, and first.
   - A still whose arm shows behind the words is swapped for the next best one (`_fit_photos`, `ARM`).
3. **Tag photos** (`tag_photos`): Claude looks at each new photo in `Clip Covers/People Photos/<Name>/` once and
   records the person, expression, angle, which side of the picture they face, and whether they're talking or
   listening. Cached in the state file by the photo's fingerprint.
4. **Plan** (`_plan`, prompt `PLAN_PROMPT`, guide `clip_covers_guide.md`, `clip_covers_master_prompt.md`): Claude reads
   the transcript and first says what the clip is really about, by name (`subject`), and which true moments are its strongest
   (`moments`). Then it returns the mood, the topic ("pillar"), the line that carries the clip, 3 picture ideas for the reel
   cover, and 3 options (hook, payoff word, photos, and for YouTube what each template needs: the story and its two pictures, a
   quote, a full picture). `check_plan` checks it for the template the clip is made in; problems go back to Claude once, and a
   quote or full picture that is still missing is asked for once more on its own (`clip_covers_templates.fill`).
   Then `clip_covers_stills.at_moments` looks closely (four times a second) through the three moments the covers are about, for faces
   turned to the other person, and `_fresh` gives each cover the ones with the expression its moment asks for.
5. **Pictures** (`_find_pictures`), only for the formats the clip is for:
   - reel cover (`find_backdrop` → `_scene_pictures` → `_vet`): one AI picture per idea (Cloudflare, then the backups);
     Claude checks each (`VET_PROMPT`) and anything that fails is deleted. Each idea gets a second try.
   - YouTube (`clip_covers_story.find`): only what the clip's template shows: two pictures per option, one wide one, or none
     beside a quote. Real photographs first (a named person's own folder, the
     show's library, stock tools that are switched on, the free photos in the Wikipedia articles Claude names, and a search
     of Wikimedia Commons to top up); Claude looks at all of them in one go
     (`CHECK_PROMPT`), up to 12 for each place, with their titles. The order (`look`): real photos of the very thing; then that very
     thing made with AI; only then photos of something else that tells the same, at last of the plainest thing. Before 2026-12-24 something
     else came before AI, and a disco ball on a staircase stood for "a packed dance floor". Never AI for a real person: when nobody has a
     photo of them like that, the place becomes one for a thing (`_instead`), so two photos stay two. The titles are
     there for a reason: without them a trail in Finland stood for Canada, a 2008 phone for a recent live video, and a
     Bible for "an open book".
6. **Draw** (`render`: `clip_covers_youtube.py` and `clip_covers_templates.py` for YouTube, `_render_instagram` for the reel) and **check**
   (`render_checked`: the text checklist and the phone test). A hook too small to read on a phone is rewritten shorter by
   Claude once (`_fit_phones`, `SHORTEN_PROMPT`); the new words are kept only if they pass, and words the editor typed are
   never touched. **Download in 4K** on a cover, or **Download all three** (`save_covers`,
   `download`), saves the clip's formats in 4K in Final Covers, each cover, and each template of it, in its own file with its headline
   in the name, and hands them to the browser: one picture as it is, more as a zip with the picture credits. A 4K file has to look like
   its preview (`_like_its_preview`), else it isn't saved.
7. **A stranger looks** (`clip_covers_viewer.check`), YouTube only: see "What a thumbnail has to do".

**Changes afterwards** go through `clip_covers_edits.py`: the editor writes what should change (English or Hinglish), Claude
answers with the smallest set of settings, the code checks them, changes those and nothing else, redraws only the covers they
touch, and says plainly what changed and what couldn't be done. If anything fails the covers stay as they were.

State lives in `Podcast Brain/Clip Covers/covers.json` in the workspace, and the covers worked on before in `earlier.json` beside it.
Nothing is written into episode folders.

## The menu of texts (Shashank, 2026-12-28)

Three covers of clip 7 were true to the clip and made nobody feel anything. He sent his own **master prompt for thumbnail texts** (word for word in
`backend/app/clip_covers_text_prompt.md`; it is not the designer's master prompt, which is about the picture) and asked for "a system where you extract
the best possible texts ... and present it to me as a menu in the main window allowing me to choose ... you give a mockup of how the thumbnail will look
and then, we make the final 3 thumbnails". `clip_covers_texts.py`:

1. **Write texts** (`write`, `_write`): after the transcript and stills (`clip_covers._prepare`, shared with `_make`) Claude names the clip's core emotion and
   the belief behind it, then 4 to 6 stories, each with a feeling, a moment, both expressions and picture ideas of its own, and 5 to 10 texts. `checked` drops a text that
   breaks a word rule, comes twice, or rests on a line nobody says. A text whose line was garbled says "listen before you use it".
   "Write more texts" sends what was there and what he said about it along.
2. **Show mockups** (`mock_up`): the real renderer with the real faces from each text's own moment. The pictures take minutes each, so grey cards say what will be there (`sketch`).
3. **Make the final thumbnails** (`finish`): `clip_covers._make` with `final` set. `for_plan` tells Claude what was chosen, and `keep` puts the words, faces, moment and feeling back
   whatever the plan says. Each cover has its own `mood` (`mood_of`), because a clip can hold more than one feeling. `from_menu` marks these words: nothing rewrites
   them, but new covers without the menu don't inherit them the way they do words the editor typed.

**Every picture is clear at one look** (Shashank, 2026-12-28: "we need to serve them stuff on a platter like they see it and they figure it out"): the picture
shows exactly what the words say (`clip_covers_story.KNOWN`), and `clip_covers_glance.py` checks it. Somebody who gets only the words and what is in the
picture says why it is there. If it takes a clever step, another picture is chosen, twice at most; then the mockup says so. It runs before mockups are
drawn, and for YouTube thumbnails made without the menu.

**What is being chosen comes first** (Shashank, 2026-12-28, with new mockups behind a closed line: "i chose new texts it still shows the old ones"): while a clip is at the menu
or its mockups (`choosing`), those are open at the top, the mockups before the texts, and the covers finished earlier stand below under their own heading.

**Only the chosen format** (Shashank, 2026-12-28: "it should not mock up shorts covers if i have selected YT Thumbs and vice versa"): mockups and finished covers are drawn, and
pictures looked for, only for what the clip is for (`formats_of`). Switching it later takes the other format off the mockups and draws the new one (`only_wanted`). The switch at the
top of the page also reaches clips that are listed but not started, unless the clip was set by itself (`makes_own`).

### Three rules from the first finished ones (Shashank, 2026-12-28)

| Rule | His words | How |
|---|---|---|
| **The viewer is at stake, not the guest** | "the text should put mass appeal first always ... when we bring the viewer in as the stake, there is a higher chance of getting clicks ... "Oh This happens to sherry mann too??" that emotion" | `clip_covers.MASS_APPEAL`, in the menu's and the plan's question. Each text says what a viewer thinks about their own life (`viewer`); one that is only about the guest is thrown away (`checked`). It still has to be what the clip says |
| **Pictures of what people know** | "visually send a message using things that are popular, people that are popular, companies that people know of" (Coldplay, not a lamp, for "Why foreigners never leave India") | `clip_covers_story.KNOWN`. A famous person only when the clip speaks of them or they are a well-known example of exactly what the words say, clear in one second ("why did we use sharukh khan?", about one nobody had mentioned); else the guest's own photo from then, or the real thing. They may fill the Full picture: always a real, free photo with its credit, never AI, nobody who doesn't fit the words, no politicians or religious leaders |
| **"Two photos" ONLY for a transformation** | "We need to make sure this template is ONLY used in texts that show transformation of some kind" | Each cover has its own template (`fitting`): with "Two photos" chosen, one whose story is "two sides" gets Full picture, in the mockups too. On the menu a text counts when its direction has a change (`story`) and its words are about it (`change`); such a text says **Fits the transformation template** on the menu, with what changes from what to what ("there should be something that tells me"). Someone can still switch a finished thumbnail by hand, and the page says it doesn't suit |

Covers that are there stay on the page during all three steps, also when a step fails (`editing`). `want` ("texts" or "covers") says which job goes on after the page asked who
the host is. **Skip the menu** still makes three covers in one go, by the same word rules.

**Found on the same day, on his Windows PC (clip 7):**
- "clip 7 .mp4" gave a guest's folder ending in a space. Windows can't make one, so no still of the guest was saved. Names are tidied (`tidy_name`, `clean_name`).
- Google Flow's ordinary pictures are 756 px tall, under `AI_MIN_SIDE`: every reel cover stayed black. The large size is asked for unless the picture is a small print (`tools.make_image`).
  Then the check turned all of them down for the small star Flow puts in the corner. It is told to let that pass (`STAR`): a reel cover never shows that corner.
- Whisper writes at most 224 tokens for 30 seconds of sound, and Hindi in Devanagari needs more in fast talk: the best two stories were missing. Clips are heard in pieces of
  12 seconds, without the example sentence (`transcribe_worker.pieces`). A clip written down before, with a line that breaks off, is heard once more (`must_listen`). Episodes still use the old way.
- Windows won't replace a file while it is read: the state file is tried again for a moment (`_when_free`).

## What a thumbnail has to do (2026-12-24)

The podcast team's head, in a voice note Shashank passed on: the bot hears a word and grabs a picture. "Five minutes, billion views" showed a
microphone and a concert crowd and never said that it was about the song “3 Peg”; "A pizza shop song?" was so general that nobody would
watch it; the expressions look random, so somebody has to check them by hand; and the yellow frame runs across people's ears. Shashank then
had it learn about thumbnails for half an hour (his notes: `Clip Cover Bot/Thumbnail psychology (2026-12-24).md` on his Mac, with all
sources), asked for samples first, corrected them, and said "great". What came out of it:

| Rule | How |
|---|---|
| **Name what the clip is really about** (the song, person, place, event, figure) before designing anything | `subject` in the plan; the pictures show that very thing, never something that only shares a word with it |
| **Names are spelled as they are.** The transcript has what they sound like: Sharry Mann's song “Aate Di Chiri” came out as “Aate Di Chidi”, which is a film | `clip_covers_names`: songs in Apple's public catalogue, the rest in Wikipedia; a clearer headline keeps them (`as_checked`); the page asks the editor to check them |
| **A headline sounds like something a person would say.** Not "Pizza dough became song" | `PLAN_PROMPT`, `JUDGE` |
| **A tale about somebody else is not the guest's own.** "Same drunk father, opposite sons" stood next to Taapsee: a tale told in the clip | `PLAN_PROMPT`; the stranger's judge changes a headline that could be taken that way |
| **Three different true moments,** not three wordings of one. In 363 recent clips of 14 Indian podcast channels, which moment is shown mattered more than how it looks | `moments`, `_moment_problems` |
| **6 words at most** (Shashank, 2026-12-29; it was 7, and 5 and 4 before; the 3 to 5 in his text master prompt no longer counts). The name of a song or a film goes in quote marks, counts as one word and keeps its own language, in Latin letters | `words`, `NAMED`, `hook_problem`; the page counts the same way (`wordCount`) |
| **Expressions from the moment itself,** fitting what is told there | `at_moments`, `guest_face`, `host_face`, `_fresh`, `NEAR` |
| **They look at each other:** "it should be a rule of thumb ... if the frames allow". Not at the camera, not up, down or away | `turn` (measured), `looks_over`, `ordered_photos`; such a pick goes back to Claude while there are better ones |
| **The HM logo is their file,** "this is our branding, it should remain like this only": black on white, never redrawn | `HM` is traced from it; `hm_plate` puts it on a white plate in One quote, `hm_circle` in a white circle with a yellow edge in the two others |
| **The frame stands at the very edge** | `_frame`, `FRAME` |
| **Two photos only for a change** (2026-12-28, `fitting`); the others get Full picture. **It always has two,** which tell the story together (how it began, what came of it) | `told`; a place that stays empty is made with AI, then looked for twice more, the last time as something plain |
| **Never a guessed face.** A sample went out with a face far too large, behind the words, because no face was found in a half-copied photo and its place was guessed | `_person` and `_place_person` leave such a photo out; `ordered_photos` never offers it |
| **Every finished thumbnail is looked at:** both faces in place and the same size, nothing over them, looking at each other | `looked_at` ("faces" in the checks); `_fit_photos` swaps a photo that fails |

**The stranger** (`clip_covers_viewer.py`): one Claude gets nothing but the three small thumbnails, in a folder of their own, and says what each
clip seems to be about, how sure it is (1 to 5) and what it didn't understand. A second one, who has read the clip, says whether that is
right. A thumbnail the stranger didn't get is made clearer once (words, pictures or both), and so is a picture they couldn't make out; if that
doesn't help, the first version comes back and the page says so. Words the editor typed are never changed. It is the opinion of an AI, not a test with viewers: YouTube Studio's own
"Test and compare" is that.

## Directions, learning and the team's own photos (Shashank, 2026-12-29)

- **Edit words → Give a direction** (`clip_covers_directions.py`). The editor says where the words of one finished cover should go ("Use the word
  mindset here"); Claude writes about six, each resting on a line of the clip (`checked`), and the editor picks one. Only the words change. The
  direction comes before the show's rules; a text that breaks one says which (`against`, shown as a note). Never given up: true to the clip, and
  letters the covers can draw.
- **What it has learned** (`clip_covers_learning.py`, the page `/clip-covers/learned`, the file `Clip Covers/learned.json`). `note` writes every
  choice down in one sentence. After three new ones, with nothing else running, Claude turns them into preferences. One is used from the second
  choice on, or when the team switches it on or writes it. What the team wrote or corrected is never changed, what it deleted never comes back.
  `for_prompt` gives them to the menu of texts, the plan and the directions. Tests set `PB_LEARN=off`.
- **Photos from a Drive link** (`clip_drive_photos.py`): a link and the guest's name. Each photo goes to `People Photos/<Name>`: the host is known by the
  face, everybody else is that guest; one it isn't sure of is marked on the page. Left out, and said so: no clear face, two people, HEIC and
  camera raw. The bot still takes stills from every clip. `_fresh` takes the given photo with the exact expression first, the least used one, then a
  still from the moment. A removed photo goes to `Clip Covers/Removed Photos`.

## Stopping a job (Shashank, 2026-12-29)

The Stop button beside a running job (`stop`, `app/stopping.py`) ends Claude, the transcriber or ffmpeg at once, cancels a picture Flow is making, and
keeps the clips after it from starting. What a clip had before stays. `Stopped` is a BaseException, so `except Exception` lets it through. A new long
step has to go through it: start programs with `stopping.run` or `stopping.running`, wait with `stopping.sleep`, give a ThreadPoolExecutor
`**stopping.helpers()`. Covers that are drawn already stay when only the last check is stopped.

## When Google Flow fails (Shashank, 2026-12-29)

Clip 7's thumbnails came out with library photos and nobody was told: both Flow windows stood on Flow's start page. Now `flow_broll._opened` opens the
project used last (kept in `podcast-brain-project` beside that account's Chrome profile), or makes one called "Podcast Brain", and asks again once. When
Flow still makes nothing, `tools.flow_trouble` says why in plain words (`plainly`): at the top of the clips on the page, with a button that checks Flow
again and ends the waiting time, and in the clip's own message with the covers it is about (`_without_flow`).

## The designer's master prompt (YouTube thumbnails)

| Part of the prompt | How the bot does it |
|---|---|
| 1. Photorealistic, premium, not AI-looking | Real photos of both people, never redrawn, standing in their own studio: the room comes from each person's own photo, blurred and darkened (`_room`, `_wall`, `LIGHT`). No glow, no shadows on letters |
| 2. Guest left, host right, headline centre, pictures at the bottom | Fixed places in `clip_covers_youtube.py` (`SPOTS`, `WORDS`, `PRINTS`), measured from Shashank's four examples (below). The "spacing" check fails a thumbnail whose words touch a face |
| 3. Real faces, the exact photo asked for | The page shows every photo to choose from and takes a new one (`swap_photo` with a key, `put_photo`) |
| 4. Change only what was asked | `clip_covers_edits.py`; every element's place depends only on its own setting, and tests compare the pixels |
| 5. Supporting pictures the editor supplies | **Use my own** under each picture (`clip_covers_story.put`): cropped to its place, otherwise untouched |
| 6. Bold condensed capitals; white, black and deep red; headline never changed | Oswald, drawn a little heavier (`HEAVIER`), a long payoff narrower instead of smaller (`SQUEEZE`); `COLOURS` (white + deep red is the default); `own_words` marks typed headlines, which nothing rewrites |
| 7. Pictures that tell the story | `STORIES`: a "... to ..." story shows its left print in black and white and gets an arrow to the right one, "two sides" doesn't |
| 8. 16:9, sharp, clean cut-outs | Drawn at 4K; `_take_out_wall` removes the wall from soft hair edges |
| 9. Concept, approval, create, change | The three drafts are the concepts, **Download** is the approval |
| 10. Honest, short answers | The message after a change says what changed and what was "Not done", and never claims more |

Where the prompt and Shashank's earlier rules meet: thumbnail words are in simple **English** (except names) and **7 words at most** (its Hinglish
is about talking with the editor). The topic colours now colour **reel covers only**. The yellow frame, "Ft. Guest" and the HM
logo stayed: the prompt doesn't mention them, and it says to keep what wasn't asked to change.

### The theme (Shashank's four example thumbnails, 2026-12-23)

"We need to build our thumbnails in this theme while keeping the color scheme and everything else like we do." The examples are
in `Clip Cover Bot/Theme examples (2026-12-23)` on his Mac, not in the repo: they show the guest, partly drawn by AI. Taken from them,
measured in 1280 x 720 units:

- **Faces** close and whole, both the same size (`FACE_H` 330). Dark hair may run behind the words, a hand or a light sleeve may not
  (`ARM`, by brightness).
- **Words** in up to three lines that fill the middle, the payoff huge. A **red box** stands behind the payoff or behind the first
  line (`BOXES`, `box_for`: covers take turns, and the page has a menu for it), with a **brush stroke** under the last line (`_stroke`).
- **Two tilted photo prints** with a white edge (`PRINTS`, `_card`) and a **hand-drawn arrow** (`_arrow`). A print is cropped around
  the face in it (`card_crop`).
- **The logo and the name (Shashank, 2026-12-29), in Two photos and Full picture (`sign`):** the HM logo small in a circle at the bottom on
  Himeesh's side, level with "FT: GUEST" on yellow under the guest. The logo stands left of YouTube's time stamp. One quote keeps its own.
- **Before that, "FT. GUEST"** in capitals behind a short bar, bottom left. The HM logo moved in front of it, because the prints now fill the
  bottom centre.

Kept as ours: the dark studio, white + deep red, the yellow frame, a few English words, and real people only in real photos.
The examples' **light wall** is what the word colour "Black and deep red" now looks like (`wall` in `COLOURS`).

In the examples the prints show the guest then and now. The bot looks for real, free photos of a famous guest by their name, in
Wikimedia Commons' album of them, which is often sorted by year (`_Free.of_person`), and compares the face with the one it
remembers (`clip_covers_stills.shows`), so somebody else never ends up on their thumbnail.

What the prompt asks that the bot can't do alone: film stills, old photos of the guest and achievements that only exist in
someone's phone have to be put in with **Use my own**; and a face is only as sharp as the photo in People Photos.

## The templates (Shashank, 2026-12-23)

He saw five drawn examples of templates that work for other podcasts and chose two: "along with our previous template which we are
using right now, I want you to build these templates in podcast brain as well, there should be a toggle ... where the user can
choose a template before the images are generated and once the images are generated, there should be a drop down menu in individual
thumbnails where the user can change the design".

| Template | What it is | Rules of its own |
|---|---|---|
| **Two photos** (`prints`, the default) | The master prompt's thumbnail in the theme above | Unchanged: covers from before there were templates count as this one, and it draws the same pixels |
| **One quote** (`quote`) | The guest alone, close up on the right, beside the words, the main one in yellow, "FT." and their name on yellow below, the HM logo at the top in the centre | Covers **made** in it get lines the guest **really says**: `was_said` looks each up in the transcript, and Hindi may be translated, faithfully. **The words always stand in double quotes** (Shashank, 2026-12-28: "the main text should be in double quotes", and about words the guest never said: "yes i'm okay with that"); the page says when they aren't the guest's exact words (`checked`), and asks for the guest's name when it is missing (`NAME_IT`). A cover switched to it keeps its own text: Claude looks once whether the guest says it (`ask_whether_said`), and if not there are no marks |
| **Full picture** (`full`) | One picture behind them both, the headline at the bottom, its end on yellow | The picture is a **thing or one person everybody knows (a real photo), never a place or an event**: a wedding behind them would say they were there. Claude judges it with what the heads and words cover greyed out (`covered`). A grainy photo is calmed (`_calmed`), and faces in it never make the bot zoom in |

- **Before making:** the menu on the page sets it for every clip that has no template of its own (`settings.template`); the drop-down on a
  clip sets it for that clip (`choose`). What counts is what was chosen when Make covers was pressed.
- **Afterwards:** the drop-down on each thumbnail (`change`) or a request in words. A picture the new design needs and the cover doesn't
  have yet is found first (under a minute). Pictures stay with the cover, so changing back brings back exactly what was there.
- **The text never changes with the template.** The first version put one of the guest's quotes in place of the headline when a thumbnail
  was switched to "One quote". Shashank, the same day: "When i change the template on a thumbnail THE TEXT REMAINS THE SAME". A cover has
  one text (`hook`, `accent`), in every template and on the reel cover; only the editor changes it.
- **The menu's pictures** (`samples`) are drawn by the same code as the real thumbnails, so they always show the true design. Shashank asked
  for "crash testing dummies", "TEXT GOES HERE" and "a random stock image"; they are in `backend/app/stand_ins`, with where they
  come from in `CREDITS.md`. Bump `SAMPLE_VERSION` when a template's drawing changes.
- **A fourth template:** a name in `TEMPLATES`, a drawing in `DRAW`, its picture places in `PICTURES`, what Claude is asked for in `ask_for`, and
  its labels in `labels`. The page shows it by itself. The three other examples he saw (a yellow-framed picture, side by side, a big
  number) are on his Mac in `Clip Cover Bot/Console preview/Template ideas (2026-12-23)`.

## Earlier thumbnails (Shashank, 2026-12-24)

"There should be a section where the thumbnails I have worked on previously can be loaded back into the dock in order to make changes
if required and I should be able to name them." Until then a clip taken off the page, or covers replaced by new ones, left only their
finished pictures behind. `clip_covers_earlier.py`:

- **What is kept** (`keep`): every cover that is downloaded, taken off the page with its clip, or replaced by new covers. It is kept as
  the design it is (words, photos, pictures, template, and what the bot needs to know of the clip), with a picture of it.
- **Once for each look** (`look_of`). A kept cover never changes: a changed copy is kept as another one, so nothing gets lost. Its
  number, its name and what can't be seen on it don't make it another look.
- **Loading one back** (`load_back`) puts a copy on the page as a clip record of its own with that one cover (`loaded`), so everything
  that works on a cover works on it. It keeps the number it had. One that is on the page as it is isn't added again.
- **Names** (`rename`, `rename_cover`): a cover goes by its headline until someone names it. The name goes along with every version made
  from it. It doesn't change the names of the files in Final Covers.
- **What this needs from the rest:** `clear_old` spares the pictures a kept cover still uses; a clip's number, and so its folder, is never
  used again (`next_number`); `set_guest` names every card of the same clip and the kept covers; the credits file of a clip counts what
  was saved from every card of it (`_write_credits`).

## The rules (Shashank's decisions so far; the editor can change them)

| Rule | Why / where it's enforced |
|---|---|
| Guest always on the **left**, Himeesh always on the **right**, on both formats | His rule. `_people`, `LAYOUT_SPOTS`; YouTube: `SPOTS`. Only "One quote" shows the guest alone, on the right |
| **Faces the same size** | "kabhi koi bada chotaa nahi hona chahiye". Measured eyes-to-mouth with the bundled YuNet face finder (`face_box`), not loose face boxes |
| They **look at each other**; guest mid-sentence, Himeesh listening | "must feel like they are talking". Tag `facing` + `talking`; a photo facing the wrong way is mirrored |
| **Expressions match the emotion**; no smiles on serious, emotional, shocking or controversial clips | `WRONG_FOR`; a smiling pick on such a clip is sent back |
| Every option uses **different photos** of both people and a **different picture idea** | `_fresh`, `_option_from` |
| Hook: **6 words at most** (Shashank, 2026-12-29), says one feeling, simple **English** except names and at most one familiar Hindi word | `MAX_WORDS`, `HINDI_WORDS`, `FAMILIAR`, `hook_problem`. Only from what was actually said: it can ask or tease, never claim |
| **One huge payoff word** on YouTube, on the deep red box or right under it | He chose one huge word (mockup "A"); the colours are the master prompt's. Claude picks the word (`accent`) |
| **Topic colours on reel covers**: relationships crimson, money emerald, mindset/psychology sapphire, everything else the book's yellow | `PILLARS`. Deep, rich shades, never bright. YouTube uses the master prompt's colours instead |
| **Brand "Blueprint"**, from Himeesh's book *The Manifestation Blueprint*: black, yellow `#F0C02F`, the **HM logo**, traced from his own file (`HM`, `hm_plate`) | An earlier redraw from a small screenshot was thinner than the real one; on 2026-12-24 he sent the file: "it should remain like this only" |
| YouTube always uses **Oswald** (tall, narrow); Instagram words use the picker's font, default **Inter Black** | His choices |
| YouTube layout: faces big at the edges, words centred, up to two tilted prints at the bottom centre, thin yellow frame, "FT: GUEST" under the guest and the HM logo in a circle on Himeesh's side; bottom right kept clear for YouTube's time stamp | The master prompt's composition, with the frame, name and logo he had approved on 2026-12-16. `clip_covers_youtube.render` |
| **Text checklist** on every cover: leading, alignment, contrast ≥ 4.5:1, hierarchy (payoff ≥ 1.5× the rest), tracking, and a **phone test** at the smallest size shown | `render_checked`, `_mobile`, `MIN_CONTRAST`. Contrast is fixed by darkening only a thin halo round the letters, so the picture still shows |
| **Real people are never AI-made.** Himeesh, guests and famous people come only from photo folders | Hard rule. `PICTURE_STYLE` says "no recognisable real person"; famous people use `People Photos/<Name>/` or a freely licensed stand-in |
| On YouTube, **real photographs before AI pictures** | The master prompt: "NOT AI-generated", "use genuine uploaded photographs wherever possible". `clip_covers_story.look` |
| AI pictures are **clear and sharp**: under 1000 px a side is dropped (`AI_MIN_SIDE`); Claude rejects soft, glitchy, watermarked pictures or made-up text | He called a soft one "blurry". Better a black panel than a bad picture |
| Picture ideas come from a **quoted line** of the clip, show the stakes, and avoid clichés (hourglass, clock, light bulb, chess piece, road sign) | An unrelated hourglass was "not relevant". He liked ideas showing an anonymous person alone in the exact moment described |
| **Clean cut-outs**: no chair, wall or studio colour in hair or clothes | MODNet portrait matting (`_matte`), `_clean_matte`, `_key_wall` (only for one clear green/teal/blue backdrop, see `_wall_hue`), `_decontaminate`, `_despill`. Bump `CUTOUT_VERSION` when the cut-out changes |
| Instagram: important things inside the middle 3:4 that the profile grid shows | `SAFE_TOP`, `SAFE_BOTTOM` |
| Clips can come from a **Google Drive link** (one clip or a shared folder) pasted on the page (`clip_drive.py`, reusing the episode importer's download). Files already brought in are skipped by Drive id, and a clip whose content is already on the page is deleted after download. **Cancel** stops it: clips already in stay, the half-downloaded one is removed, and the same link brings the rest later | Shashank, 2026-12-16: "for new clips there will be a column to add google drive link right?"; 2026-12-28: "there should be a cancel button" |
| Each clip is for a **Reel cover**, a **YouTube thumbnail** or **Both** (`MAKES`, `formats_of`, `set_makes`); only that format is drawn, checked and saved. New clips take the page's choice (`settings.makes`, default Both) | Shashank, 2026-12-16: "there should be a toggle for reel cover and yt thumbnail which i can choose before uploading" |
| Every saved cover is 4K: Instagram 2160 × 3840, YouTube 3840 × 2160, as JPEG under 2 MB | Shashank, 2026-12-16: "all images should be in 4K". A 4K thumbnail is about 0.8 MB, well under YouTube's 2 MB limit |

## Picture makers (Settings → Connected tools)

- **Cloudflare AI pictures (free)**: FLUX.1 schnell, free daily allowance. Paste a Workers AI API token. If the token
  can't look up its account (a "Workers AI" template token can't), paste `AccountID:token`, or the Account ID can be
  stored as `account` next to the key in `data/tools.json`. The model refuses a `seed` field. About 5 s a picture.
- **Pollinations (free backup)**: off by default; 768 px and watermarked, so the size rule rejects it anyway.
- **Google Imagen**: paid, about $0.04 a picture, with a monthly limit.
- **Free photographs, no key** (always on, `_Free` in `clip_covers_story.py`): the pictures at the bottom of the YouTube
  thumbnail come first from the photos in Wikipedia's articles. Claude names 3 to 5 articles, the bot reads their pictures and
  keeps freely licensed JPEGs, the best match by title, description and what they are filed under first. If a wish finds
  nothing, say it differently or name what is really in the photo ("a phone on a tripod filming the sunset"): added details
  rule good photos out. Wikimedia Commons' search only tops up: it is often "too busy"
  (that is an answer, not "nothing found") and matches every word, so searches are one or two nouns. Both are asked one
  question a second. Who to credit is saved with every picked cover.
- **Google Flow** makes pictures for YouTube thumbnails at no credits (`flow_broll.picture`, about a minute each, one after the other), through
  the same connection as the AI b-roll. Always asked wide with the subject in the middle, because Flow leaves a small star in the lower
  right corner: a print shows only the middle, and on a full picture the star is behind Himeesh. It is never painted out. It works through them for `SCENE_TIME` at most, one for each cover first: the pictures for a
  clip are made next to the real photos found, for scenes no photo library has; Claude then sees both and takes what tells the story best: a made picture of exactly what is wanted goes before a real photo that only
  comes close. When Flow made a picture but couldn't hand it over (its menu opens slowly on a busy Mac), it is fetched from Flow
  afterwards (`_fetched`) and not made again.
- **Flow's pictures cost no credits, but there is a limit:** after about twenty in one day it said "You've reached your usage limit. Please
  try again later". A clip needs two or three.
- **A second Google account for Flow** (Shashank, 2026-12-24: "when flow fails on my office google id, switch to ... my personal flow, when the
  credits run out"): Settings, Connected tools, Google Flow, **Sign in to a second account** opens a Flow window of its own
  (`~/.flow-mcp-backup`, `flow_broll.where`), where its owner signs in once; **Check Flow** then checks both. `tools._flow_turns` asks the first
  account, and the second when that one fails or has no credits left today. The first one is then left alone until the next day ("why are you
  still writing prompts on the office account"); the second one rests for ten minutes after two failures in a row (`FLOW_REST`), and while
  both rest nobody waits for Flow (`tools.ready`). Each has its own credits. A free Google plan has no 2K pictures: its own size is taken. Whose accounts they are is written nowhere: only their Chrome windows know.

## Open questions (for the editor to decide)

1. Should the reel cover follow the master prompt too? For now it keeps the Blueprint look and the topic colours.
2. Sizes and places are measured from Shashank's four examples. To adjust them: `SPOTS`, `FACE_H`, `WORDS`, `PRINTS`, `LIGHT` in
   `clip_covers_youtube.py`.
3. A still is only as sharp as the video: from a 1080p clip the faces look a little soft in 4K. Clips exported in 4K, or a
   proper photo set of Himeesh (some listening, some serious), would look sharper; his own photos are used first.
4. Hook wording can read oddly ("The live I regret").

## Installing on another computer

The bot was built and tested on one Mac, but it will run on a different computer. Nothing in the code depends on that
Mac. On the new one:

- Set up Podcast Brain as usual (`docs/DEVELOPERS.md`): `./start` installs the Python packages and the interface on its
  first run. It also needs `ffmpeg`/`ffprobe`, and the `claude` CLI signed in to a Claude plan (the bot plans covers and
  tags photos through it).
- Fonts (Oswald, Inter, Manrope) and the HM logo ship in the repo, nothing to install.
- The cut-out model (MODNet) and the face finder ship in the repo too, so there is nothing to download. The page only
  offers its older, bigger model if that one can't run.
- Settings → Connected tools: paste the Cloudflare token (and Account ID if its test asks). Keys never travel with the
  repo; the one used in testing stays on the test Mac.
- **Himeesh's face** isn't in the repo, because the repo is public. Copy `Clip Covers/Faces/Himeesh.json` from the old
  computer into the same folder, and he is known there too. Without it the bot asks once, on the first clip: it shows the
  faces it found, and one click on Himeesh is remembered from then on.
- Photos are optional. Good ones of Himeesh and the guests in `Clip Covers/People Photos/<Name>/` are used before stills.
- The target is a newer Apple-silicon Mac. Build a fresh `.venv` there (never copy the Intel one) and install ffmpeg
  for Apple silicon (e.g. `brew install ffmpeg`). Transcription there uses MLX Whisper instead of faster-whisper, so
  onnxruntime (the cut-outs) is named in `backend/requirements.txt` itself: nothing else would bring it along.
- Timings in this guide were measured on the slow test Mac; expect a modern machine to be several times faster.

## How to work on it safely

- **Never touch the live console** (port 8765) or the live workspace while testing. Use a scratch workspace:
  `PB_WORKSPACE=<scratch>/ws PB_SETTINGS=<scratch>/settings.json PB_TOOLS=<scratch>/tools.json`, and a different port
  for a test console. Don't run anything that triggers `crossep.recover()` against the live workspace.
- **No tests, restarts or heavy jobs while a compilation cut (ffmpeg) is running** on the machine; check first.
- Run only the relevant test files: `.venv/bin/python -m pytest backend/tests/test_clip_covers*.py
  backend/tests/test_clip_drive.py backend/tests/test_tools.py -q` (about 230 tests). The full suite is slow on low-power machines.
- After changing `ClipCovers.tsx`, run `npx tsc -b` and `npm run build` in `frontend/`.
- Keys are pasted by a person in Settings; never write keys into code, logs or commits.
- Two things stay fixed whoever is deciding, because they protect people rather than the design: never put AI-made
  likenesses of real people (Himeesh, guests, famous people) on a cover, and never test on the live console or write keys
  into code. Everything else is the editor's call.
- When the editor changes a rule, update the table above with the new rule and his reason.

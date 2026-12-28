# Podcast Brain console

The console is a window onto your Podcast Brain workspace. It shows each episode's transcript, the ideas found in it, the reels, carousels and quote cards made from it, the fact-checks, and everything waiting for your decision. It runs only on your own computer. It goes online only when you ask it to: to download a file from a Google Drive link, or to run a task with Claude. The one exception is automatic transcription, which downloads its speech model once, the first time it runs.

## Opening it

**On a Mac:** double-click **Start Podcast Brain.command** in this folder. The first time, it takes a few minutes to set itself up. After that it opens in a few seconds. Your browser opens the console at http://127.0.0.1:8765.

Leave the small Terminal window open while you use the console. Closing it closes the console.

**On Windows:** double-click **Start Podcast Brain.cmd** in this folder (or the **Podcast Brain** shortcut on the Desktop or Start menu, if Claude added one). It works the same way: a few minutes the first time, then a few seconds, and the black window must stay open while you use the console. Production steps use the bash that comes with Git for Windows.

**Anywhere else, or if something goes wrong:** ask Claude to start it for you.

The first setup needs Python 3.11 or newer and Node.js 22 or newer on the computer. If one is missing, the window says so.

### Where your workspace goes

The console reads the workspace folder at `workspace/Podcast_Brain_Workspace` inside this folder. Unzip your latest workspace zip there. The workspace is never uploaded to GitHub; only the console's code is.

## Simple mode and Expert mode

The switch at the top right of every page picks how much the console shows. Each browser remembers its choice.

- **Simple** (the default) is for the team. An episode opens on its **To-do** list: one card per job in plain words, such as "Approve reel 1 for making and posting", with a green, amber or red light and the button that does it. Red means stuck, amber means it needs a look, green means done. Record codes stay hidden behind each card's **Details** link. The menu is short: To-do, Pieces, Ideas, Transcript, Files and Media.
- **Pieces** (Simple mode) shows one piece at a time: a preview, what is said in it with a plain verdict on each fact-check (for example "Fine to post as Ritu Agarwal's own view"), the checks already done, and the buttons **OK to make**, **OK to post** and **Ask for changes**.
- **Ask for changes** takes your own words. They are written to the decision log as a change request on that version of the piece, and the next run revises the piece with them, checks it again and brings it back to the to-do list. A change request also reopens an episode you wrapped up.
- **Delete an episode** with the bin button on its card on the home page. It moves the whole episode folder to `Podcast Brain/Deleted Episodes/`, so it disappears from the console but nothing is lost: **Undo** right away, or **Restore** later from **Recently deleted** at the bottom of the home page. **Delete for good** there removes the folder (it asks twice). An episode Claude is working on can't be deleted until it is paused. The episode's number stays used in the ID ledger, so a new episode never reuses it. Each change records a workspace checkpoint.
- **Ready-to-post images** (on a carousel's page in Pieces) turns the carousel into 1080 × 1350 PNGs. For each slide the console takes three stills from the episode video at the moment the slide talks about, uses the clearest, and sets the slide's own words on it in three looks: Bold, Minimal and Warm. **Swap picture** picks another of the three stills; **Download all** gives a zip of one look. A words check flags slides whose words don't fit at a readable size, claims that still need a fact-check sign-off, and dark stills. The images are saved in `Final Deliverables/Carousel images/<carousel> v<version>/`; the dossier is not changed. It needs the episode video under Media and FFmpeg (Pillow draws the slides; the fonts are bundled in `backend/app/fonts`, under the SIL Open Font Licence).
- **Compilations** (in the menu, and on the home page once there are two episodes) makes one YouTube video on one idea, with every guest's view. **Find ideas across episodes** has Claude read every episode's transcript and suggest ideas that guests from different episodes talk about, with the moments in each. **Make this compilation** has Claude plan the cut list: Himeesh asking the question first, then the guests' answers, 10 to 12 minutes (shorter when the guests don't share more on the idea). **Ask for changes** plans it again with your words. **Cut this video** cuts it on this computer: 1920 × 1080, a title card that fades after 4 seconds, each person's name when they first appear, no captions (wide YouTube videos don't carry them), soft music from the Music Library, and the timestamps for the YouTube description (**Copy for YouTube**). Everything is saved in `Podcast Brain/Cross-episode Compilations/`; no episode's dossier is changed. Compilations are no longer made from a single episode.
- **Clip covers** (in the menu) makes Instagram reel covers and YouTube thumbnails for clips. The YouTube thumbnail follows the designer's master prompt ([backend/app/clip_covers_master_prompt.md](backend/app/clip_covers_master_prompt.md)). Paste a Google Drive link to a clip or a shared folder of clips under **Add clips from Google Drive**, or put finished clips in `Podcast Brain/Clip Covers/Clips Inbox/` (or point the page at another folder, such as a synced Google Drive folder) and press **Check for new clips**. Choose first whether they're for a **Reel cover**, a **YouTube thumbnail** or **Both**, and a **template** for the thumbnails: **Two photos** (described below), **One quote** (the guest alone, close up, beside something they really say in the clip) or **Full picture** (one strong picture behind both of them, the headline at the bottom). The menu shows each one with crash test dummies and a stock picture as stand-ins; the drop-down on a finished thumbnail changes its template later, and its text stays the same. Then **Write texts**: Podcast Brain writes down what is said, works out what the clip makes people feel, and gives you a menu of texts, grouped by story, by Shashank's own rules ([backend/app/clip_covers_text_prompt.md](backend/app/clip_covers_text_prompt.md)). Tick up to six (or type your own, or ask for more), press **Show mockups** to see each with the real faces, pick up to three and press **Make the final thumbnails**. **Skip the menu** makes three covers in one go instead. Either way, Podcast Brain writes down what is said in the clip on this computer, Claude works out what the clip is really about and plans covers for its three strongest moments, and they appear side by side. The faces come from those very moments. At the end a "stranger" who knows nothing about the clip looks at each thumbnail and says what they think it is about: the page shows it, and one they didn't get is made clearer first. While it works, a bar shows how far it is and about how long is left. Each cover has Himeesh and the guest cut out, with expressions that match the mood (**you don't have to add photos**: it takes about a dozen stills of each from the clip itself, and remembers Himeesh's face and every guest's on this computer; your own photos in `Clip Covers/People Photos/<name>/`, one folder per person, look sharper and are used first), pictures that tell the clip's story (at the bottom of the YouTube thumbnail: two of them, real photographs wherever one can be found; at the top of the reel cover: a **curiosity picture** made by AI), made free by **Cloudflare AI pictures** (FLUX.1 schnell, a free daily allowance: set it up in Settings, Connected tools, with a Workers AI token (and, if the test asks for it, your Account ID, a colon, then the token)) and checked by Claude before use, and **3 to 5 words, 7 at most,** that make people want to watch (a name in quote marks counts as one). Choose the exact photo of each person or add your own, put in your own pictures, type your own words (they are used exactly as typed), or **Ask for changes** in your own words, in English or Hinglish: only what you ask for changes, and the page says what was done and what couldn't be. Every option comes as an **Instagram cover** (1080 × 1920) and a **YouTube thumbnail** (1280 × 720, by the designer's master prompt and Shashank's example thumbnails: the two close up at the edges in their own studio, the words in the middle in white with the main word huge, a deep red box behind it or behind the first line and a brush stroke under them (or black and deep red on a light wall, or black and white), two tilted photo prints at the bottom that tell the story, with an arrow and the first one in black and white when it turned into the second, a thin yellow frame, and the HM logo with "FT. <GUEST>" bottom left); the guest is always on the left and Himeesh on the right, looking at each other (a photo looking the other way is mirrored), with their faces the same size (measured from the eyes and mouth by OpenCV's small YuNet face finder, bundled under its MIT licence). Each shows a **text checklist** (leading, alignment, contrast, hierarchy, tracking, on YouTube also spacing, and a mobile test at the size a phone shows it); when the words don't stand out enough, the area behind them is darkened until they do. **Download in 4K** on a cover, or **Download all three** at once (one zip file), hands them to your browser and also saves them in `Clip Covers/Final Covers/`, each in its own file with its words in the name: the Instagram cover at 2160 × 3840 and the YouTube thumbnail at 3840 × 2160, both JPEGs under YouTube's 2 MB limit, ready to post. Every thumbnail you download, take off the page or replace with new covers is kept under **Earlier thumbnails**: give it a name, find it again, and **Load back** puts a copy on the page to change. Everything important stays inside the middle 3:4 that the profile grid shows. **The look, "Blueprint",** comes from Himeesh's book The Manifestation Blueprint and is the same on every reel cover: black, the book's yellow, clean bold capitals, "HIMEESH MADAAN" at the top and the book's yellow band with "FT. <guest>" at the bottom. **The font** of the reel cover's words is chosen on the page, each shown on a real cover: Inter Black (the default), Manrope ExtraBold or Oswald, all open-licence and bundled. **The topic colour** of the reel cover's highlight box says what the clip is about: crimson for relationships, emerald for money, sapphire for mindset and psychology, and the book's yellow for everything else. Claude picks the topic; change it with **Topic** on the clip.
  - **Pictures behind the people:** generic scenes (a map, a storm, money) are made by AI when **Google AI pictures (Imagen)** is switched on in Settings, Connected tools (about $0.04 a picture, with a monthly limit); otherwise a freely licensed stock picture is used. Famous real people (for example Putin in a clip about Russia) only ever come from the show's own folders: put their photos in `People Photos/<Full Name>/`. Until then a freely licensed photo stands in, and the page says so.
  - **Cutting people out** uses MODNet, a small portrait cut-out model (26 MB, Apache 2.0) that comes with the console and keeps single curls of hair while leaving the studio chair out. Anything left in the wall's colour (the chair, the wall seen through hair) is then taken out, except on the face. The older general model (176 MB, **Download it** on the page) is only a backup.
- **Captions** go only on vertical reels, always in Roman script: English words in English spelling and Hindi words in everyday Hinglish ("aur har saal"), even though the transcripts are written in Devanagari. Claude turns the caption lines into Roman script before they are burned in; if Claude can't be reached, a built-in letter-by-letter transliteration is used, so captions are never in Devanagari.
- **Expert** shows every page below, every record code and every log, as before. The To-do list and Pieces are there too.

Dark mode follows the computer's setting until someone picks Light or Dark in the menu.

## What each screen is for

| Screen | What you see | What you can do |
|---|---|---|
| **Home** | Every episode, with its validation result and how many decisions are waiting. | Open an episode. |
| **Pipeline** | The twelve stages from registration to publication, and where the episode is stuck and why. | Click any record to open it. |
| **Transcript** | Every segment, word for word, with the speaker and time. Claims and sensitivity flags are marked on the segment. | Search the transcript, or show only segments with claims or flags. |
| **Opportunities** | The ideas found in the episode, ranked, with their scores. | Pick which ideas to make, and in which formats (Decisions inbox). |
| **Asset review** | Each reel, carousel, compilation and quote card, laid out like your review pack: cut list, slides, scores, QC results, approvals and version history. | Give an editorial, production or publication approval. Print the review pack or save it as a PDF. |
| **Claims** | Every factual claim, how far it was verified, the evidence, and where it is used. | Filter by status, high-impact, or needs your review. |
| **Decisions inbox** | Everything waiting for you or the senior reviewer, with the reason and the rule behind it. | Make the shortlist decision, review a sensitivity flag, give approvals. |
| **Logs** | Decision log, defect log, activity log and workspace history. | Read and filter. These logs are never edited. |
| **Validation** | The latest validator report. | Re-run the validator. This never changes anything. |

## Searching

Type in the **Search everything** box at the top left, or press **/** on your keyboard to jump there, then press Enter. It looks through pieces, ideas, claims, flags, quotes, the transcript and the logs.

- Every word you type must appear in a result, so add a word to narrow the results down.
- You can search for an ID such as `CLM_0028` or `DEF-006`.
- Text is matched exactly as it is stored. A Hindi word only matches if it is written the same way as in the transcript. Nothing is transliterated or translated.

## Printing the review pack or saving it as a PDF

1. Open **Asset review** and click **Review pack (PDF)**. To print one piece, open it and click **Print or save as PDF**.
2. Tick the pieces you want in the pack.
3. Click **Print or save as PDF**. In the print window, choose **Save as PDF** as the printer to get a file.

The pack starts with a cover page: the episode, the dossier version, the validation result and a table of the pieces. Each piece then starts on a new page. Quotes and transcript text are printed exactly as stored. Every collapsed note is printed open. The full pack for EP_0001 is about 75 pages, because every QC record is included, so tick fewer pieces for a shorter pack.

## Making a decision

Nothing changes in your workspace until you have seen exactly what will change and confirmed it. Every decision takes two clicks:

1. **Preview.** The console lists every record that will change, what it changes from and to, and the new IDs it will use. Nothing has been saved yet.
2. **Confirm.** The console saves a new dossier version and checks it with the validator. It records the decision in the activity log and the decision log, and saves a workspace checkpoint.

If the validator finds a new error, nothing is saved and the console tells you why. Choices are never approved in bulk; each item is listed before you confirm. The console never changes a fact-check result or a QC outcome.

## Words you will see

- **Dossier**: the episode's file of record. Each saved change makes a new numbered version; old versions are kept.
- **Validation**: an automatic check that the dossier follows the rules. **Errors** must be fixed or accepted, **warnings** are worth a look, and **unresolved** items are decisions still to make.
- **Accepted known error**: an error you looked at and chose to accept, recorded in the defect log. For EP_0001 that is DEF-006.
- **QC**: the quality check each piece goes through. **Passed with notes** means it can go ahead, with notes to read.
- **Editorial approval**: you accept a piece. **Production approval** lets it be produced. **Publication approval** lets it be posted.
- **Senior reviewer**: critical sensitivity flags must be reviewed by a senior reviewer, not the editor.

Hover over any label in the console to see the exact code stored in the file.

## Running a task with Claude

Open an episode and go to **Run**. It shows the next task and anything waiting for your decision.

- **Dry run** builds exactly what Claude would get, on a throwaway copy. It uses no Claude and changes nothing.
- **Run with Claude** does the task for real, after you confirm. It uses your own Claude plan through Claude Code, so there is no separate bill. Claude can only read the task's files; it cannot change your workspace. Each reply is saved in the task's IN folder.
- One task runs at a time. If your plan's usage limit is reached, the task pauses and says when the limit resets. Press **Resume** after that; nothing is lost.
- When the replies are in, **Review and merge** shows each record. Untick any you reject (with a reason), preview the change, and confirm. The console checks the proposal, validates the new dossier version and records everything, as was done for EP_0001.

Claude Code must be installed on this computer and signed in with your Claude account. If it isn't, the Run page says so. Ask Claude to set it up for you.

## Version 1: everything else

- **Auto-run.** On an episode's Run page, press *Start auto-run*. It runs only the kinds of step you switched on in **Settings**, merges a finished task by itself only if you switched merging on, and always stops at your decisions: transcript acceptance, shortlist, flag reviews, quote picks, approvals, reading a production script, a 20-point score disagreement, validator errors and failed proposal checks. *Pause* stops it starting anything new. If your Claude plan's limit is reached it pauses the task and resumes it after the reset.
- **Settings** (left sidebar): which steps auto-run, the Claude model for each component, and a token cap per episode. Kept on this computer only.
- **Correction message.** If a reply has no JSON block, *Send the correction message* asks the agent once, in the same conversation. A second failure is written to the episode's defect log for you.
- **Timestamp check (DEF-004).** A merge is refused if a reply carries a time later than when it was received.
- **Quote pick.** On the Run page, choose for each quote version whether it goes to QC. Recorded in the decision log only (the dossier has no field for it).
- **Status changes** the console makes itself (ideas up for shortlist, pieces sent to QC, claims pending verification, production READY) go through the same preview and confirm.
- **Task detail.** Click any task ID to see the package that went out, every reply, receipts, the proposal report, SYNC.md and the activity log entries.
- **Media.** Upload the episode video or audio on the Media page (checked with ffprobe); watch media and rendered outputs in the built-in player, frame by frame.
- **Production (Doc 16).** After a piece is accepted and approved for production, the engine runs pre-production QC, marks the task READY, and asks the Production Engine for pass 1. You read its script; the console runs it only after you tick and press *Run the script* (commands that reach the network, need admin rights or delete outside the work folder are refused). You watch the output, write the viewing checklist, and the evidence goes back as pass 2. Post-production QC follows. FFmpeg must be installed on this computer.

Known limits: the console needs Claude Code installed and signed in; production needs FFmpeg; the "fresh helper" test mode used in the cloud can't continue a multi-message conversation.

---
Developer notes: [docs/DEVELOPERS.md](docs/DEVELOPERS.md)

## Version 2: automatic transcription

When you add an episode's video or audio (from Google Drive or by uploading it) and the episode has no transcript yet, the console writes a first draft of the transcript itself, on your computer. On a Mac with an Apple chip it uses MLX Whisper on the graphics chip; anywhere else it uses faster-whisper, on an NVIDIA graphics card if the Windows PC has one that works. Videos are also written with that card. It costs nothing, needs no API key, uses none of your Claude plan, and the audio never leaves the computer.

- **The first time** it downloads the speech model once from the internet (about 3 GB for *Best accuracy*, about 1.6 GB for *Faster*). After that it works offline. Setting it up adds a few minutes to the first start.
- **Hinglish.** It is told the speech is Hindi and to write English words in Hindi letters, the same way your supplied transcripts are written. It can still get names, brand names, jargon and people talking over each other wrong, and occasionally turns an English sentence into Hindi.
- **Progress** shows on the **Sources** page in plain words ("Writing down what is said: 12 of 58 minutes done, about 20 minutes left"). You can stop it there. Hover over it for the engine and model.
- **The result** is saved in Original Transcript as "<file name> - automatic transcript.txt", one line per part with its start and end time. Its card says it was written automatically and is not checked by a person yet, and lists the parts Whisper itself was least sure of. Silence that Whisper filled in, and the same line repeated over and over, are left out.
- **Nothing uses it unchecked.** The Input Manager registers it, Transcript Intelligence is told it is a machine transcript and which parts were unclear, and you accept the transcript on the Run page before anything is analysed.
- **It's your choice, per episode.** At the top of each episode's **Sources** page, pick *Write it automatically* or *I'll add a transcript myself*. With your own, nothing is transcribed. If you add your own transcript while an automatic one is being written, the automatic one stops and nothing of it is saved. Switching to *Write it automatically* with the video or audio already there starts it at once.
- **Settings → Automatic transcription:** choose what new episodes start with (then press **Transcribe** next to a file), choose *Best accuracy* or *Faster*, and list names and words it should know (the host, guests, your brand) so it spells them right more often.
- **How long:** on an Apple-chip MacBook Air, very roughly 15 to 30 minutes for an hour of audio with *Faster*, and longer with *Best accuracy*. The page shows its own estimate once it has started.

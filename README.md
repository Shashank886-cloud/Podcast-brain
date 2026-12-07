# Podcast Brain console

The console is a window onto your Podcast Brain workspace. It shows each episode's transcript, the ideas found in it, the reels, carousels and quote cards made from it, the fact-checks, and everything waiting for your decision. It runs only on your own computer and never sends anything to the internet.

## Opening it

**On a Mac:** double-click **Start Podcast Brain.command** in this folder. The first time, it takes a few minutes to set itself up. After that it opens in a few seconds. Your browser opens the console at http://127.0.0.1:8765.

Leave the small Terminal window open while you use the console. Closing it closes the console.

**Anywhere else, or if something goes wrong:** ask Claude to start it for you.

The first setup needs Python 3.11 or newer and Node.js 22 or newer on the computer. If one is missing, the window says so.

### Where your workspace goes

The console reads the workspace folder at `workspace/Podcast_Brain_Workspace` inside this folder. Unzip your latest workspace zip there. The workspace is never uploaded to GitHub; only the console's code is.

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

## What is not built yet

The engine that runs the steps for a new episode is not built yet. That covers importing from Google Drive, a dry run, single tasks, auto-run and production. It comes in Milestone 4. Before it makes its first paid AI call, it will show you the estimated cost and wait for your OK.

---
Developer notes: [docs/DEVELOPERS.md](docs/DEVELOPERS.md)

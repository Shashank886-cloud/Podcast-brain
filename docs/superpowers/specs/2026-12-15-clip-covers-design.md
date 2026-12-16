# Clip covers: Instagram reel covers for the clips page

Shashank, 2026-12-15. The discussion notes are in "Podcast brain/Clip Cover Bot/discussion-notes.md".

## Intent
Each clip on the clips page gets a cover (the Instagram reel thumbnail) that matches its mood. The covers should build a recognisable identity, so people on Discover think "this is Himeesh's reel", and the grid should show one theme.

## Rules (Shashank's)
- Instagram covers only. Topic images go into the cover; the clip video is never edited.
- Hook text: **4 words max**, and it must make the viewer curious or create a need to watch. It doesn't have to be a question.
- The expressions match the mood. A serious topic gets serious faces of Himeesh and the guest.
- Topic images (a named person, a real event, a recognisable thing) go in only when the clip is about one. Example: Putin and a mushroom cloud behind the two faces, with "World War 3?".
- References to learn from, not to copy: Raj Shamani, Mel Robbins, Diary of a CEO, Prakhar Gupta.

## Approaches considered
1. **Inside the Podcast Brain console (picked).** A new page and a new module. It reuses transcription, the licensed image search, Claude runs, fonts and Pillow drawing, and needs no second app on the low-power Mac.
2. A separate console. It duplicates code, two apps compete for the Mac, and nothing is shared. Rejected.
3. Canva templates. A paid API and an online dependency. Rejected for now.

## Design
- **Module:** `backend/app/clip_covers.py`, built like `crossep.py`: its own state file, one job at a time, nothing written to any episode dossier.
- **Folders,** under `Podcast Brain/Clip Covers/`:
  - `Clips Inbox/`: drop clips here. Settings can point to another folder instead, such as a Google Drive folder synced to the Mac.
  - `People Photos/<Name>/`: photos of Himeesh and each guest, one folder per person.
  - `Final Covers/`: the finished 1080×1920 PNG covers, each with a credits file for its background images.
  - `work/<clip>/`: drafts, transcript, Claude's files.
- **Steps per clip:**
  1. **Check for new clips** finds new files in the inbox.
  2. **Transcribe** runs the existing Whisper worker (the "fast" model) in its own process.
  3. **Tag photos:** Claude looks at each new photo once (small copies) and records the person, expression, angle and gaze. The tags are saved in `photos.json` by file fingerprint.
  4. **Plan:** Claude reads the transcript, the photo tags and the cover guide (`clip_covers_guide.md`). It returns the mood, the line that proves it, the guest, whether there's a recognisable topic and what to search for, and 3 options (layout, hook of 4 words or fewer, Himeesh photo, guest photo). The console checks it (word count, Roman script, photos that exist and belong to the right person) and sends problems back once.
  5. **Background:** for a topic, the show's B-roll Library first, then Wikimedia Commons images with free licences (`reel_broll.from_library` / `from_commons`). The credit is kept.
  6. **Draft:** 3 cover drafts are drawn at half size (540×960) in the house style.
- **On the page:** Swap Himeesh photo, Swap guest photo, Swap background, Edit words (4 words max enforced), Pick this cover (draws the full 1080×1920 into Final Covers), and Ask for changes (re-plans with the editor's words).
- **Cover layout:**
  - 1080×1920. Faces and words stay inside the centre 3:4 band (y 240–1680), which the profile grid shows.
  - Layouts: `duo` (Himeesh and the guest side by side), `solo` (the guest large) and `quote` (one face, the words large).
  - Mood sets the accent colour; the house style sets the fonts, background treatment and the brand tag, so every cover reads as one show.
- **House styles:** 3 starter directions to pick between on the page (one used for every cover): "Ink" (near-black, white type, one bright accent), "Signal" (deep colour field, heavy type, yellow highlight) and "Paper" (warm off-white, dark type, editorial). This is a starting point until the brand look is designed with Shashank.
- **Cut-outs:**
  - A photo with transparency (PNG cut-out) is used as is.
  - Otherwise, when the person-segmentation model is installed, the person is cut out on the Mac (onnxruntime, already installed). It is a one-time download started by the editor with a button.
  - Otherwise the photo is placed as a framed panel cropped around the face (OpenCV face finder).
- **Text:** hooks are in Roman script (English or everyday Hinglish), like the reel captions, written only from what is said in the clip. They may ask; they never claim something the clip doesn't say.
- **Real people:** a person shown in the background is a real, licensed photo, never AI-made.

## Left open
- The final brand look (fonts and colours) is to be chosen by Shashank after seeing the starter styles on real clips.
- The study of the four reference pages (browsing them) feeds `clip_covers_guide.md` later.
- CTR or reach feedback from Instagram is for later.

## Update, same day: Shashank's reference covers
Shashank shared six reference reel covers ("do not copy these styles these are just references") and said: "for generic scenes you have full creative AI liberty, for real people you'll pull from the folders as discussed". This replaces the layout parts above:
- **People:** cut out, large and low, poster-style, with their bodies fading into the dark under the words. There are no framed panels. The cut-out model (rembg's `u2net_human_seg.onnx`, 176 MB, checked by SHA-256) runs on the Mac through onnxruntime and is trimmed to a band around each face, so studio sofas and chairs don't come along. Without the model, photos fade in softly.
- **Backdrop:** a generic scene at the top, made by AI when the new "Google AI pictures (Imagen)" connected tool is on (about $0.04 a picture, monthly limit, `personGeneration: dont_allow`), else a stock picture. Famous real people come only from the show's folders (`People Photos/<Full Name>` or the B-roll Library). A Commons photo stands in, marked on the page, until the show adds one.
- **Words:** two lines, the payoff word(s) on the second line in the accent colour, "Ft. <guest>" under them, and the show's mark top left (a PNG in `Clip Covers/Brand/` or the library's `Brand/` folder replaces the name).
- **Layouts:** duo, solo and scene (the picture leads). **Looks:** Ink, Signal and Cinema, all dark.


## Update: the brand look "Blueprint" and topic colours (Shashank, same day)
- Shashank asked for premium, classy branding for Himeesh Madaan, taken from his book The Manifestation Blueprint (black, the book's yellow, clean type, clean background). It replaces the three starter looks (Ink, Signal, Cinema) and the mood colours.
- The look:
  - "HIMEESH MADAAN" in spaced yellow capitals at the top, like the book's author line.
  - Tall condensed capitals in Oswald (SIL Open Font License, bundled with its licence).
  - A white first line, and the payoff line big in the topic colour.
  - The book's yellow band with "FT. <GUEST>" at the bottom.
  - A black background with a soft warm glow; topic pictures in black-and-white.
- **Topic colours (pillars), Shashank's idea:** relationships crimson #CE3A4A, money emerald #1EAA70, mindset/psychology sapphire #407ADE, everything else the book's yellow #F0C02F. He agreed to the deeper shades and to the fourth colour. Claude picks the pillar in the plan; the editor can change it on the page (Topic). Only the payoff line changes, while the name and the band never do.
- Mood still guides expressions and words but no longer sets a colour.

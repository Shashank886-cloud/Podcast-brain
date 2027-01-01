"""The show's caption look, added to every finished reel and compilation by the console itself.

Shashank, 2026-12-11: "use it WHENEVER reels or any video is cut, to create edited and finished videos with stylised
captions". The looks come from the caption styles of OpenChatCut (an open-source editor he shared): words light up as
they are said, a few words at a time, with a bold outline and a little motion. OpenChatCut itself renders through a
headless browser, 20 to 30 times slower than FFmpeg on his Intel Mac, so it is not run here. Its ideas are rebuilt
with FFmpeg's subtitle renderer (libass): the same looks in seconds, with the bundled Noto Sans Devanagari font so
the Hindi words show correctly.

How it fits the cut: the Production Engine's script makes the video without captions and gives the subtitle file
(one cue per spoken phrase, timed to the finished video). After the script runs, the console keeps that clean video
in the work folder and burns the chosen look into the finished file. The clean copy lets a look be changed later
without cutting again.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from . import gpu
from .engine import settings as cfg

FONTS = Path(__file__).with_name("fonts")
FONT = "PB Captions"  # Noto Sans Devanagari at weight 800, made static (OFL): libass cannot pick a weight from the variable font
FONT_FILE = "PBCaptions-ExtraBold.ttf"
VIDEO_EXT = (".mp4", ".mov", ".m4v", ".mkv", ".webm")
MARK = "CAPTIONS ARE ADDED BY THE CONSOLE"


@dataclass(frozen=True)
class Look:
    name: str            # what the editor sees
    says: str            # one plain sentence about it
    words_per_page: int  # most words on screen at once (0 = the whole phrase)
    highlight: str       # colour of the word being said, as #RRGGBB ("" = no highlight)
    grow: bool           # the word being said grows a little
    box: bool            # words sit on a dark bar
    size: float          # text size, as a share of a reel's height; 16:9 videos use 1.2 times that share of their height
    font: str = ""       # libass font name ("" = the bundled PB Captions face)


LOOKS = {
    "highlight": Look("Word highlight", "White bold words with a dark outline; each word turns yellow as it is said. "
                      "Up to five words at a time.", 5, "#FFD84A", False, False, 0.05),
    "pop": Look("Pop", "Big bold words, three at a time; the word being said grows and turns pink.", 3, "#FF2E63", True, False, 0.064),
    "classic": Look("Classic", "White bold words with a dark outline, a whole phrase at a time, no highlight "
                    "(the look the show used first).", 0, "", False, False, 0.046),
    "boxed": Look("Boxed", "White words on a dark see-through bar, a whole phrase at a time, like film subtitles.", 0, "", False, True, 0.044),
}
# the show's own look, from its sample reels (Shashank, 2026-12-14, "this is how we edit our reels"): small clean words,
# left-aligned just below the middle; a white line that fills in word by word over a smaller gold line
LOOKS["show"] = Look("Our reels (two lines)", "Small clean words on the left: a white line that fills in word by word, "
                     "and a smaller gold line under it. The look of the show's own reels.", 7, "#F2C14E", False, False, 0.034,
                     "Inter Medium")
# the same two lines as they are in the show's newest reels (reel4_v17, Shashank, 2027-01-01: "take a look at how the captions are and how they are sized"), measured there: bigger, tighter, a deeper gold,
# each word comes in as it is said, and both lines always stand at the same height, in the space the Reels Cutter leaves for them
LOOKS["reel"] = Look("Our reels (word by word)", "A white line and a smaller gold line under it, always at the same height; each word comes in as it is said. "
                     "The look of the show's newest reels.", 9, "#FFB020", False, False, 0.0474, "Inter Medium")
SHOW_FONT_FILE = "Inter-Medium.ttf"
DEFAULT = "pop"  # Shashank, 2026-12-11: "I like the pop style"


def chosen() -> str:
    k = (cfg.load().get("captions") or {}).get("look") or DEFAULT
    return k if k in LOOKS else DEFAULT


def available() -> bool:
    """FFmpeg can draw captions here (it was built with libass)."""
    exe = shutil.which("ffmpeg")
    if not exe or not (FONTS / FONT_FILE).exists():
        return False
    try:
        out = subprocess.run([exe, "-hide_banner", "-filters"], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.TimeoutExpired):
        return False
    return bool(re.search(r"^\s*\S+\s+ass\s", out, re.M))


def instructions() -> str:
    """The captions part of a reel's or compilation's production instructions."""
    if not available():
        return ""
    look = LOOKS[chosen()]
    return (f"\n\n{MARK} (the editor's standard for every vertical reel). Do NOT burn subtitles or any caption "
            "text into the video yourself, even where the format says burned-in subtitles: leave the picture clean. "
            "Give the subtitle file in the ```srt block instead, timed to the FINISHED video (0 = the first frame of "
            "the output), one cue per short spoken phrase of at most about eight words, the words exactly as spoken. "
            f"{ROMAN_RULE} After your script runs, the console burns them into a vertical video, in the lower third, in "
            f"the show's caption look ({look.name}: {look.says}). Wide 16:9 YouTube videos get no captions on screen. "
            "Make one video file per production task.")


ROMAN_RULE = ("Write every caption in Roman script, never Devanagari (the editor's rule): English words in normal "
              "English spelling even where the transcript writes them in Devanagari (ऑप्टिमिस्टिक -> optimistic), and "
              "Hindi words in everyday Hinglish spelling (और -> aur, नहीं -> nahi, क्योंकि -> kyunki).")


def wide(video: Path) -> bool:
    """A horizontal (YouTube) video: Shashank, 2026-12-11, "in youtube horizontal videos we don't need captions"."""
    w, h = _size(video)
    return bool(w and h and w > h)


# ------------------------------------------------------------------ subtitles in, timed words out

TIME = re.compile(r"(\d+):(\d{2}):(\d{2})[,.](\d{1,3})")


def _secs(t: str) -> float:
    h, m, s, ms = TIME.match(t.strip()).groups()
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms.ljust(3, "0")) / 1000


def read_srt(text: str) -> list[dict]:
    cues = []
    for block in re.split(r"\n\s*\n", (text or "").replace("\r", "").strip()):
        lines = [x for x in block.split("\n") if x.strip()]
        i = next((n for n, x in enumerate(lines) if "-->" in x), None)
        if i is None:
            continue
        a, b = lines[i].split("-->")
        try:
            start, end = _secs(a), _secs(b.split()[0])
        except (AttributeError, IndexError):
            continue
        words = " ".join(re.sub(r"<[^>]+>|\{[^}]*\}", "", x) for x in lines[i + 1:]).split()
        if words and end > start:
            cues.append({"start": start, "end": end, "words": words})
    return cues


def _norm(w: str) -> str:
    return re.sub(r"[^\w]", "", (w or "").lower())


def realign(cues: list[dict], heard: list[dict] | None) -> list[dict]:
    """Subtitle cues moved onto the words actually heard in the video, when the file is off by seconds.
    A render script's subtitle file can drift from the audio (a reel made 2026-12-14 had cues 4.5 s early at 28 s,
    8.6 s early by 88 s, so "buying wrecked cars" showed over the firewood b-roll). The cue's own words are found in
    what Whisper heard, in order; a cue none of whose words are found moves by the same amount as its neighbours.
    Nothing heard, or nothing matching (a Devanagari hearing of a Roman-script file): the cues stay as they are."""
    if not heard or not cues:
        return cues
    import difflib
    mine = [(ci, _norm(w)) for ci, c in enumerate(cues) for w in c["words"]]
    theirs = [_norm(h.get("word", "")) for h in heard]
    sm = difflib.SequenceMatcher(None, [w for _, w in mine], theirs, autojunk=False)
    hits: dict[int, list[int]] = {}
    for blk in sm.get_matching_blocks():
        for k in range(blk.size):
            ci, w = mine[blk.a + k]
            if w:
                hits.setdefault(ci, []).append(blk.b + k)
    shift: dict[int, float] = {}
    span: dict[int, tuple[float, float]] = {}
    for ci, idx in hits.items():
        if len(idx) * 2 < len(cues[ci]["words"]) and len(idx) < 3:
            continue          # one stray word in common proves nothing
        a, b = heard[min(idx)]["start"], heard[max(idx)]["end"]
        span[ci] = (a, b)
        shift[ci] = a - cues[ci]["start"]
    if not shift:
        return cues
    known = sorted(shift)
    out, prev_end = [], 0.0
    for ci, c in enumerate(cues):
        if ci in span:
            a, b = span[ci]
            b = max(b, a + min(c["end"] - c["start"], 0.6))
        else:
            before = [k for k in known if k < ci]
            after = [k for k in known if k > ci]
            near = ([shift[before[-1]]] if before else []) + ([shift[after[0]]] if after else [])
            d = sum(near) / len(near)
            a, b = c["start"] + d, c["end"] + d
            if after:   # a cue that was heard keeps its place: this one gives way
                nxt = span[after[0]][0]
                b = min(b, nxt)
                a = min(a, b - 0.3)
        a = max(a, prev_end, 0.0)
        b = max(b, a + 0.3)
        out.append({**c, "start": round(a, 3), "end": round(b, 3)})
        prev_end = b
    # a cue runs until the next one starts when that is close (no flicker between lines)
    for i in range(len(out) - 1):
        if 0 < out[i + 1]["start"] - out[i]["end"] < 0.4:
            out[i]["end"] = out[i + 1]["start"]
        out[i]["end"] = min(out[i]["end"], out[i + 1]["start"])
    return out


def _weight(w: str) -> float:
    # longer words take longer to say; Devanagari vowel signs and the virama don't add a beat
    return max(1.0, len(re.sub(r"[ा-्ँ-ः\W]", "", w)) or 1.0)


def timed_words(cue: dict, heard: list[dict] | None = None) -> list[dict]:
    """Each word of a cue with its own start and end. Uses the words Whisper heard when they line up one for one;
    otherwise shares the cue's time out by word length."""
    ws = cue["words"]
    if len(cue.get("at") or []) == len(ws):
        starts = [max(cue["start"], min(x, cue["end"])) for x in cue["at"]]
        return [{"word": w, "start": a, "end": max(a, b)} for w, a, b in zip(ws, starts, [*starts[1:], cue["end"]])]
    if heard:
        mine = [h for h in heard if cue["start"] - 0.25 <= (h["start"] + h["end"]) / 2 <= cue["end"] + 0.25]
        if len(mine) == len(ws):
            out, t = [], cue["start"]
            for i, (w, h) in enumerate(zip(ws, mine)):
                s = max(t, min(h["start"], cue["end"]))
                e = cue["end"] if i == len(ws) - 1 else max(s + 0.05, min(mine[i + 1]["start"], cue["end"]))
                out.append({"word": w, "start": s, "end": e})
                t = e
            return out
    total = sum(_weight(w) for w in ws)
    out, t = [], cue["start"]
    span = cue["end"] - cue["start"]
    for w in ws:
        d = span * _weight(w) / total
        out.append({"word": w, "start": t, "end": t + d})
        t += d
    out[-1]["end"] = cue["end"]
    return out


# ------------------------------------------------------------------ the ASS file

def _ass_time(s: float) -> str:
    cs = max(0, round(s * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def _colour(hex_rgb: str, alpha: int = 0) -> str:
    h = hex_rgb.lstrip("#")
    return f"&H{alpha:02X}{h[4:6]}{h[2:4]}{h[0:2]}".upper()


def _esc(w: str) -> str:
    return w.replace("\\", "⧵").replace("{", "(").replace("}", ")")


def _pages(words: list[dict], n: int) -> list[list[dict]]:
    if not n or len(words) <= n:
        return [words]
    k = -(-len(words) // n)  # as few pages as the limit allows, evenly filled
    size = -(-len(words) // k)
    return [words[i:i + size] for i in range(0, len(words), size)]


def build_ass(cues: list[dict], width: int, height: int, key: str, heard: list[dict] | None = None) -> str:
    if key == "show":
        return _build_show(cues, width, height, heard)
    if key == "reel":
        return _build_reel(cues, width, height, heard)
    look = LOOKS[key]
    vertical = height > width
    size = round(height * look.size) if vertical else round(height * look.size * 1.2)
    outline = max(2, round(size * (0.06 if look.box else 0.11)))
    margin_v = round(height * (0.24 if vertical else 0.07))  # lower third, below the picture in a 9:16 reel
    margin_h = round(width * 0.07)
    border_style, back = (3, _colour("#000000", 0x50)) if look.box else (1, _colour("#000000", 0x60))
    head = ("[Script Info]\nScriptType: v4.00+\nWrapStyle: 0\nScaledBorderAndShadow: yes\n"
            f"PlayResX: {width}\nPlayResY: {height}\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
            "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
            "MarginR, MarginV, Encoding\n"
            f"Style: Cap,{FONT},{size},&H00FFFFFF,&H00FFFFFF,{_colour('#050505') if not look.box else back},{back},0,0,0,0,"
            f"100,100,0,0,{border_style},{outline if not look.box else round(size * 0.22)},{0 if look.box else 2},2,"
            f"{margin_h},{margin_h},{margin_v},1\n\n[Events]\n"
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    lines = []
    hi = _colour(look.highlight) if look.highlight else ""
    for cue in cues:
        words = timed_words(cue, heard)
        for page in _pages(words, look.words_per_page):
            p0, p1 = page[0]["start"], page[-1]["end"]
            if not look.highlight:
                text = " ".join(_esc(w["word"]) for w in page)
                lines.append(f"Dialogue: 0,{_ass_time(p0)},{_ass_time(p1)},Cap,,0,0,0,,{{\\fad(60,0)}}{text}")
                continue
            for i, cur in enumerate(page):
                s = p0 if i == 0 else cur["start"]
                e = p1 if i == len(page) - 1 else page[i + 1]["start"]
                if e - s < 0.01:
                    continue
                parts = []
                for j, w in enumerate(page):
                    t = _esc(w["word"])
                    if j == i:
                        grow = "\\fscx100\\fscy100\\t(0,90,\\fscx118\\fscy118)" if look.grow else ""
                        t = f"{{\\1c{hi}{grow}}}{t}{{\\r}}"
                    parts.append(t)
                intro = "{\\fad(70,0)}" if i == 0 else ""
                lines.append(f"Dialogue: 0,{_ass_time(s)},{_ass_time(e)},Cap,,0,0,0,,{intro}{' '.join(parts)}")
    return head + "\n".join(lines) + "\n"


def _two_lines(page: list[dict]) -> tuple[list[dict], list[dict]]:
    """The show's split: a short white line (two or three words) over a longer gold one."""
    if len(page) <= 2:
        return page, []
    n1 = min(3, -(-len(page) // 2))
    return page[:n1], page[n1:]


def _build_show(cues: list[dict], width: int, height: int, heard: list[dict] | None) -> str:
    look = LOOKS["show"]
    big = round(height * look.size)
    small = round(big * 0.64)
    margin_l = round(width * 0.075)
    margin_v = round(height * 0.29)   # just below the middle of a reel, clear of the face
    gold = _colour(look.highlight)
    head = ("[Script Info]\nScriptType: v4.00+\nWrapStyle: 2\nScaledBorderAndShadow: yes\n"
            f"PlayResX: {width}\nPlayResY: {height}\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
            "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
            "MarginR, MarginV, Encoding\n"
            f"Style: Cap,{look.font},{big},&H00FFFFFF,&H00FFFFFF,{_colour('#000000', 0x90)},{_colour('#000000', 0x80)},0,0,0,0,"
            f"100,100,0,0,1,{max(1, round(big * 0.03))},{max(1, round(big * 0.05))},1,{margin_l},{margin_l},{margin_v},1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    lit, dim, lines = "\\1a&H00&\\3a&H90&\\4a&H80&", "\\1a&H9A&\\3a&HE6&\\4a&HE0&", []
    for cue in cues:
        for page in _pages(timed_words(cue, heard), look.words_per_page):
            top, bottom = _two_lines(page)
            p0, p1 = page[0]["start"], page[-1]["end"]
            for i, cur in enumerate(page):
                s = p0 if i == 0 else cur["start"]
                e = p1 if i == len(page) - 1 else page[i + 1]["start"]
                if e - s < 0.01:
                    continue

                def said(ws, offset, colour):
                    out = []
                    for j, w in enumerate(ws):
                        a = lit if offset + j <= i else dim
                        out.append(f"{{{a}\\1c{colour}}}{_esc(w['word'])}")
                    return " ".join(out)
                text = said(top, 0, "&HFFFFFF&")
                if bottom:
                    text += f"\\N{{\\fs{small}}}" + said(bottom, len(top), gold)
                intro = "{\\fad(80,0)}" if i == 0 else ""
                lines.append(f"Dialogue: 0,{_ass_time(s)},{_ass_time(e)},Cap,,0,0,0,,{intro}{text}")
    return head + "\n".join(lines) + "\n"


LINES = (1293, 1377)     # where the white and the gold line begin, of 1920
ROOM = (24, 36)          # most letters in each, so they fit beside the left edge


def _reel_lines(page: list[dict]) -> tuple[list[dict], list[dict]]:
    """Up to four words in white, the rest in gold."""
    if len(page) <= 3 and len(" ".join(w["word"] for w in page)) <= ROOM[0]:
        return page, []
    n = min(4, max(1, len(page) // 2))
    while n > 1 and len(" ".join(w["word"] for w in page[:n])) > ROOM[0]:
        n -= 1
    return page[:n], page[n:]


def _shade(w: int, h: int, end: float) -> list[str]:
    """The lower part gets softly darker, as in the show's reels, so white words can be read on a white shirt too."""
    if w >= h:
        return []
    steps, top, full = 36, 0.56 * h, 0.70 * h
    rows = [round(top + (full - top) * i / steps) for i in range(steps)] + [h]
    return [f"Dialogue: 0,{_ass_time(0)},{_ass_time(end)},White,,0,0,0,,{{\\pos(0,{a})\\bord0\\shad0\\1c&H000000&\\1a&H{round(255 * (1 - 0.58 * (i + 1) / steps)):02X}&\\p1}}m 0 0 l {w} 0 {w} {b - a} 0 {b - a}"
            for i, (a, b) in enumerate(zip(rows, rows[1:]))]


SCREEN_FONT_FILE = "Inter-ExtraBold.ttf"


def _screen_lines(screen: list[dict], w: int, h: int) -> str:
    """What is important in speech most viewers don't understand, bold in capitals under the captions, where no face ever is. A gold bar stands beside it."""
    import textwrap
    k = h / 1920 if h > w else h / 1080 * 0.62
    left, top = round(w * 0.0875), round(1490 * k) if h > w else round(h * 0.06)
    out = []
    for c in screen:
        text = c["text"].upper()
        rows = [text] if len(text) <= 20 else next((r for n in range(len(text) // 2, 99) if len(r := textwrap.wrap(text, n)) <= 2), [text])      # two rows of about the same length
        size = round(56 * min(1.0, 24 / max(map(len, rows))))
        tall, when = round(len(rows) * size * 1.12 * k), f"{_ass_time(c['start'])},{_ass_time(c['end'])}"
        out.append(f"Dialogue: 2,{when},Gold,,0,0,0,,{{\\pos({left},{top})\\bord0\\shad0\\fad(160,120)\\p1}}m 0 0 l {round(8 * k)} 0 {round(8 * k)} {tall} 0 {tall}")
        for i, row in enumerate(rows):
            out.append(f"Dialogue: 2,{when},White,,0,0,0,,{{\\pos({left + round(28 * k)},{top + round((i * size * 1.12 - 6) * k)})\\fnInter ExtraBold\\fs{round(size * 1.21 * k)}\\fad(160,120)}}{_esc(row)}")
    return "\n".join(out) + "\n"


def _build_reel(cues: list[dict], width: int, height: int, heard: list[dict] | None) -> str:
    look = LOOKS["reel"]
    k = height / 1920 if height > width else height / 1080 * 0.62
    sizes = round(height * look.size) if height > width else round(91 * k), round(62 * k)
    tops = [round(y * k) for y in LINES] if height > width else [round(height * 0.80), round(height * 0.80 + 79 * k)]
    left = round(width * 0.0875)
    head = ("[Script Info]\nScriptType: v4.00+\nWrapStyle: 2\nScaledBorderAndShadow: yes\n"
            f"PlayResX: {width}\nPlayResY: {height}\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
            "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
            "MarginR, MarginV, Encoding\n"
            + "".join(f"Style: {name},{look.font},{size},{colour},{colour},{_colour('#000000', 0xB0)},{_colour('#000000', 0x90)},0,0,0,0,"
                      f"100,100,0,0,1,{1.5 * k:.1f},{2 * k:.1f},7,0,0,0,1\n" for name, size, colour in (("White", sizes[0], "&H00FFFFFF"), ("Gold", sizes[1], _colour(look.highlight))))
            + "\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    lines = _shade(width, height, max((c["end"] for c in cues), default=0) + 60)
    for cue in cues:
        for page in _pages(timed_words(cue, heard), look.words_per_page):
            end = page[-1]["end"]
            for words, style, top, tight in zip(_reel_lines(page), ("White", "Gold"), tops, (-sizes[0] * 0.036, -sizes[1] * 0.013)):
                if not words:
                    continue
                begin, text = words[0]["start"], []
                for w in words:
                    at = max(0, round((w["start"] - begin) * 1000))
                    text.append(f"{{\\alpha&HFF&\\t({at},{at + 130},\\1a&H00&\\3a&HB0&\\4a&H90&)}}{_esc(w['word'])}")
                lines.append(f"Dialogue: 1,{_ass_time(begin)},{_ass_time(end)},{style},,0,0,0,,{{\\pos({left},{top})\\fsp{tight:.2f}}}{' '.join(text)}")
    return head + "\n".join(lines) + "\n"


# ------------------------------------------------------------------ burning it in

def _size(video: Path) -> tuple[int, int]:
    p = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                        "-of", "json", str(video)], capture_output=True, text=True, timeout=60)
    st = (json.loads(p.stdout or "{}").get("streams") or [{}])[0]
    return int(st.get("width") or 0), int(st.get("height") or 0)


def burn(clean: Path, srt_text: str, dest: Path, work: Path, key: str | None = None, heard: list[dict] | None = None,
         log: Path | None = None, at: list[list[float]] | None = None, screen: list[dict] | None = None) -> dict:
    """Draws the captions from srt_text onto clean and writes dest. Returns what it did. at: when each word of each caption is said, where that is known.
    screen: short texts under the captions [{start, end, text}] (the "reel" look only)."""
    key = key if key in LOOKS else chosen()
    from . import romanize   # Roman-script Hinglish, never Devanagari, whatever the subtitle file was written in
    work.mkdir(parents=True, exist_ok=True)
    srt_text = romanize.srt(srt_text, work / "roman_captions.json", log)
    cues = realign(read_srt(srt_text), heard)
    if not cues:
        raise CaptionProblem("The subtitle file has no captions in it.")
    if at and len(at) == len(cues):
        cues = [{**c, "at": x} for c, x in zip(cues, at)]
    w, h = _size(clean)
    if not w or not h:
        raise CaptionProblem(f"{clean.name} has no picture to put captions on.")
    work.mkdir(parents=True, exist_ok=True)
    fonts = work / "caption_fonts"
    fonts.mkdir(exist_ok=True)
    shutil.copy2(FONTS / FONT_FILE, fonts / FONT_FILE)
    if LOOKS[key].font:
        shutil.copy2(FONTS / SHOW_FONT_FILE, fonts / SHOW_FONT_FILE)
    ass = build_ass(cues, w, h, key, heard)
    if screen and key == "reel":
        shutil.copy2(FONTS / SCREEN_FONT_FILE, fonts / SCREEN_FONT_FILE)
        ass += _screen_lines(screen, w, h)
    (work / "captions.ass").write_text(ass, encoding="utf-8")
    tmp = dest.with_name(dest.stem + ".captioning" + dest.suffix)
    # relative names, run from the work folder: no quoting trouble with spaces in the episode's path
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(clean), "-vf", "ass=captions.ass:fontsdir=caption_fonts",
           "-map", "0:v:0", "-map", "0:a?", *gpu.h264("medium", 18), "-pix_fmt", "yuv420p",
           "-c:a", "copy", "-movflags", "+faststart", str(tmp)]
    p = subprocess.run(cmd, cwd=work, capture_output=True, text=True, timeout=6 * 3600)
    if log:
        with log.open("a", encoding="utf-8") as fh:
            fh.write(f"\n=== captions ({LOOKS[key].name}) on {dest.name}: exit {p.returncode} ===\n{p.stderr[-2000:]}\n")
    if p.returncode != 0 or not tmp.exists():
        tmp.unlink(missing_ok=True)
        raise CaptionProblem(f"FFmpeg could not draw the captions: {p.stderr.strip()[-400:]}")
    tmp.replace(dest)
    return {"look": key, "look_name": LOOKS[key].name, "cues": len(cues), "file": dest.name}


class CaptionProblem(Exception):
    pass


HEAR_UP_TO_S = 180  # reels: listen for each word's exact time; longer videos share a phrase's time out by word length


def heard_words(video: Path, work: Path, log: Path | None = None) -> list[dict] | None:
    """Each word's own time, from the same speech-to-text this computer already uses for transcripts (offline,
    no Claude plan). None when it isn't installed, the video is long, or anything goes wrong."""
    import os
    import sys
    from . import transcribe
    eng = transcribe.engine()
    if not eng:
        return None
    try:
        p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                           capture_output=True, text=True, timeout=60)
        if float(p.stdout.strip() or 0) > HEAR_UP_TO_S:
            return None
        model = transcribe.MODELS[cfg.load()["transcription"]["quality"]][eng]
        out = work / "caption_words.json"
        worker = os.environ.get("PB_TRANSCRIBE_WORKER") or str(transcribe.WORKER)
        r = subprocess.run([sys.executable, worker, "--media", str(video), "--out", str(out), "--engine", eng, "--model", model,
                            "--language", "hi", "--prompt", transcribe.STYLE_PROMPT, "--words"],
                           capture_output=True, text=True, timeout=3600)
        if r.returncode != 0 or not out.exists():
            raise RuntimeError(r.stderr[-300:])
        words = [w for s in json.loads(out.read_text(encoding="utf-8")).get("segments") or [] for w in s.get("words") or []]
        return [{"start": float(w["start"]), "end": float(w["end"]), "word": w.get("word", "")} for w in words] or None
    except Exception as e:  # noqa: BLE001
        if log:
            with log.open("a", encoding="utf-8") as fh:
                fh.write(f"\n=== caption word timing not available ({e}); timing words by length ===\n")
        return None


def finish(output: Path, work: Path, made: list[Path], srt_text: str | None, log: Path | None = None,
           key: str | None = None) -> list[dict]:
    """After the script: put the show's captions on each new video. The clean video is kept in work/clean.
    A video that already has its own subtitle file (same name, .srt) uses that one."""
    from . import romanize
    done = []
    videos = [p for p in made if p.suffix.lower() in VIDEO_EXT and ".captioning" not in p.name]
    for v in videos:
        if wide(v):
            done.append({"file": v.name, "skipped": "a wide YouTube video: no captions on screen (the editor's rule)"})
            continue
        own = v.with_suffix(".srt")
        text = own.read_text(encoding="utf-8", errors="replace") if own.exists() else None
        if text is None and srt_text and len(videos) == 1:
            text = srt_text
        if not text:
            done.append({"file": v.name, "skipped": "no subtitle file for this video"})
            continue
        text = romanize.srt(text, work / "roman_captions.json", log)
        own.write_text(text, encoding="utf-8")  # the subtitle file ships with the video, in Roman script
        clean = work / "clean" / v.name
        clean.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(v, clean)
        try:
            done.append(burn(clean, text, v, work, key, heard=heard_words(clean, work, log), log=log))
            contact_sheet(v, work)
        except CaptionProblem as e:
            shutil.copy2(clean, v)
            done.append({"file": v.name, "failed": str(e)})
    return done


def contact_sheet(video: Path, work: Path) -> Path | None:
    """Six frames of the captioned video on one picture, so the quality check sees the captions as they look."""
    try:
        d = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                                 capture_output=True, text=True, timeout=60).stdout.strip() or 0)
        if d <= 0:
            return None
        sheet = work / f"captioned_{video.stem}.png"
        w, h = _size(video)
        cols, rows = (6, 1) if h > w else (3, 2)
        tw = 300 if h > w else 560
        cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(video), "-vf",
               f"fps={6 / d:.6f},scale={tw}:-2,tile={cols}x{rows}:padding=6:color=white", "-frames:v", "1", str(sheet)]
        subprocess.run(cmd, capture_output=True, timeout=1800)
        return sheet if sheet.exists() else None
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


SAMPLE_SRT = "1\n00:00:00,000 --> 00:00:03,000\nYe topic bahut interesting hai to chaliye start karte hain\n"


def sample(key: str, shape: str = "reel") -> Path:
    """A still of one look, the third word lit, on a dark frame the shape of a reel or a compilation."""
    import tempfile
    d = Path(tempfile.gettempdir()) / "pb_caption_samples"
    d.mkdir(exist_ok=True)
    png = d / f"{key}_{shape}.png"
    if png.exists() and png.stat().st_mtime > Path(__file__).stat().st_mtime:
        return png
    w, h = (1080, 1920) if shape == "reel" else (1920, 1080)
    clean = d / f"blank_{shape}.mp4"
    if not clean.exists():
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=0x3a4150:s={w}x{h}:d=3:r=10",
                        # a reel: the 16:9 picture in the middle of a blurred fill; a compilation: picture fills the frame
                        "-vf", (f"drawbox=x=0:y={(h - w * 9 // 16) // 2}:w={w}:h={w * 9 // 16}:color=0x6b7a90:t=fill"
                                if shape == "reel" else "drawbox=x=0:y=0:w=iw:h=ih:color=0x6b7a90:t=fill"),
                        "-pix_fmt", "yuv420p", str(clean)], capture_output=True, timeout=120)
    vid = d / f"{key}_{shape}.mp4"
    burn(clean, SAMPLE_SRT, vid, d / f"work_{key}_{shape}", key)
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", "0.9", "-i", str(vid), "-frames:v", "1", "-vf",
                    f"scale={w // 3}:-2", str(png)], capture_output=True, timeout=120)
    if not png.exists():
        raise CaptionProblem("The sample picture could not be made.")
    return png


def restyle(output: Path, work: Path, key: str, log: Path | None = None) -> list[dict]:
    """Put a different look on videos already made, from their clean copies. No new cut."""
    if key not in LOOKS:
        raise CaptionProblem("That isn't one of the caption looks.")
    done = []
    for clean in sorted((work / "clean").glob("*")):
        dest, srt = output / clean.name, (output / clean.name).with_suffix(".srt")
        if clean.suffix.lower() in VIDEO_EXT and srt.exists() and not wide(clean):
            done.append(burn(clean, srt.read_text(encoding="utf-8", errors="replace"), dest, work, key, log=log))
            contact_sheet(dest, work)
    return done


def burns_its_own(script: str) -> bool:
    """The script draws captions itself (made before this step existed): don't add a second set."""
    code = "\n".join(line.split("#", 1)[0] for line in (script or "").splitlines())
    return bool(re.search(r"\b(subtitles|ass)\s*=|drawtext", code))

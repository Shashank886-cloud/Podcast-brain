"""The supporting pictures at the bottom of a YouTube thumbnail, which tell the clip's story (the designer's master prompt,
sections 5 and 7: clip_covers_master_prompt.md).

Real pictures come first: the prompt wants thumbnails that are "photorealistic ... and NOT AI-generated" and says to use
"genuine uploaded photographs wherever possible". So, in this order: the person's own folder in People Photos; the show's
library, the stock tools the team switched on and freely licensed photographs from Wikipedia's articles (and Wikimedia
Commons), each looked at by Claude before it can be used; and, only for what none of those has, an AI picture (when an AI
picture tool is switched on), never of a real person. The editor can take the next picture found, leave a place empty or
put in their own, and only that picture changes.
"""
from __future__ import annotations

import concurrent.futures
import hashlib
import io
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from . import clip_covers as cc
from . import stopping
from . import clip_covers_stills
from .clip_covers_youtube import STORIES, card_crop, print_size

SIDES = ("left", "right")
PLACES = (*SIDES, "full")     # "full": the one picture behind them both, in the "Full picture" template
# Shashank, 2026-12-28, about a lamp on a river behind "Why foreigners never leave India": show "some foreigners who are popular and visit india regularly
# like coldplay or Chris Hemsworth as the main image. The learning here is to visually send a message using things that are popular, people
# that are popular, companies that people know of so on and so forth".
# And later that day about Shah Rukh Khan on "Would younger you be proud?": "why did we use sharukh khan?" Nobody in the clip spoke of him.
# And then, about Kareena Kapoor Khan for "celebrate yourself" and worn shoes for "what's closest": "what's the point ... we need to serve them stuff
# on a platter like they see it and they figure it out". So what the words say comes first, and only then who is famous.
KNOWN = """The picture shows EXACTLY what the words say. The viewer does no thinking at all: they see it and they know why it is there. So show the
     scene the words talk about, literally: people doing that very thing, or the very thing or place itself. "When did you last celebrate
     yourself?" is somebody alone at a table with a birthday cake. "Why we ignore what's closest" is tourists photographing a famous
     monument while a local beside it looks at a phone. Never a symbol, a metaphor, a detail or leftover that hints at it (worn shoes on marble steps
     for a temple nearby), or anything that needs a sentence to explain. The test: cover everything but the words and the picture. Can a
     tired stranger say at once why they belong together?
     Of the scenes that pass, take the one with what nearly everyone in India knows: a famous place, brand, product or event.
     A famous PERSON only when the clip names them, or when the words are plainly about people like them ("Why foreigners never leave India": Coldplay's Chris
     Martin). Never for a role, a film line, a quote, their character or their life story: Kareena Kapoor Khan for loving yourself and Shah
     Rukh Khan for "Would younger you be proud?" were both wrong, because one has to know why, and people take them for the guest.
     The guest's own story is a photo of the guest at the time that is told (as a child, at their first show), when the design allows the guest.
     Ordinary people in it are seen from behind, from the side in shadow, or out of focus: never a stranger's face that can be recognised.
     There are no free photos of film scenes, posters or album covers. A real person is always a real photo, with their full name in "who" (never
     AI, and scene is then ""). Never next to something bad said about people like them, no politician and no religious leader, and never so that
     it looks as if they were in the conversation."""
ASK = """story: the story the two photo prints at the BOTTOM of the YouTube thumbnail tell, one of: {stories}. This design is ONLY
     for a transformation: somebody or something was one thing and became another, and that change teaches the viewer something, inspires them, or
     shows how the guest changed. Look for one: where the guest, their family or the thing they talk about was, and where it is now; or how something began and
     what came of it ("beginning to result": an empty page, then the party the song became). It makes the
     strongest thumbnail: the left print is the "before", in black and white, and an arrow runs to the right one, the
     "after". The clip must really tell it, in that order, and the hook must be about it. When there is none, never make
     one up: answer "two sides", and this cover gets the "Full picture" design instead. An observation or advice is no change ("You
     celebrate everyone except yourself").
     """ + KNOWN + """
   - left_picture and right_picture: those two pictures, each {{"show": "...", "articles": ["..."], "search": ["..."], "who": "", "scene": "", "from": "..."}}.
     Real photographs are used wherever one can be found. Each is an upright print, a little taller than wide.
       * show: exactly what is in the picture: ONE clear subject that can be photographed and is understood when it is
         2 cm wide (a place, an object, an event, an achievement). Together with the hook, the two must tell the story in
         a second. Meaning before decoration: nothing generic, no symbols, no text in it. It is the very thing the words are about,
         never something that only shares a word with them: views are not a concert crowd, and a song about whisky is not a
         microphone. Name a thing or a place many
         people have photographed, not a count, an arrangement or a staged moment ("a glass of whisky", not "three
         glasses in a row"; "a city at night from above", not "a torn letter on a doorstep").
       * articles: 3 to 5 exact titles of English Wikipedia articles whose own photos show it: the thing, the place or the
         event itself, the closest one first (["Whisky", "Old fashioned glass", "Bar"]). Most pictures come from
         there, so choose things that have a well-illustrated article.
       * search: 2 searches for a photo library, each 1 or 2 plain English nouns ("whisky glass"); longer ones find nothing.
       * who: the full name, only if it must be a real photo of a real person (never AI); else "", and then no
         recognisable face belongs in it. When the guest is famous, put them in the story: a real photo of the guest at
         another moment of their life is the strongest "after" (receiving an award, at a premiere, on stage). Then who is
         the guest, their own article comes first in articles, and show says the occasion ("Taapsee Pannu at a film
         award"). At most one of the two prints shows the guest, and never {host}.
       * scene: only when the strongest picture for this part of the story is one no photo library has (three glasses of whisky on
         the open boot of a car, people dancing behind it): that picture, described exactly, for an AI picture maker: what is in
         the middle, what is behind it, the light, and where it is (a Punjabi wedding, a street in Mumbai: this show is Indian). Things and places; people only from behind and out of focus, never the guest,
         {host} or anyone real, and no text. "" when an ordinary photo tells it as well.
       * from: the exact words in the transcript it comes from.
     The three options use different pictures."""
PER_PLACE = 12                # pictures Claude looks at for one place
ENOUGH = 4                    # with this many already found, the slow search isn't asked
SCENE_TIME = 150              # seconds: no further picture is begun after this. Google Flow makes one at a time, about two minutes each with its pauses
SEARCHES = 3                  # different words tried for one picture
ARTICLES = 5                  # Wikipedia articles looked in for one picture (all in one question, so more costs nothing)
WIKIPEDIA = "https://en.wikipedia.org/w/api.php"
COMMONS = "https://commons.wikimedia.org/w/api.php"
PAUSE = 1.0                   # seconds between two questions to the free picture library
NOT_PHOTOS = " -drawing -illustration -engraving -painting -poster -diagram -map -logo -stamp"
# categories about the file, not about what is in the photo
HOUSEKEEPING = re.compile(r"taken with|files |media |flickr|self-published|licen|gfdl|pd-|cc-|images |photographs |uploaded|assumed", re.I)
MIN_SIDE = 500                # px: smaller pictures would be enlarged on a 4K thumbnail and look soft
MIN_WIDE = 1000               # px across for the one that fills the whole thumbnail, which has to be a wide photo
MAX_UPLOAD = 40 << 20
CELL = tuple(3 * v for v in print_size())      # one print on a 4K thumbnail: Claude checks it cropped and at the size it is used
WIDE_CELL = (960, 540)


# ------------------------------------------------------------------ what Claude planned

def tidy(o: dict) -> None:
    """The story part of one planned cover, in a known shape. An unknown story becomes "two sides" (no arrow)."""
    story = str(o.get("story") or "").strip().lower()
    o["story"] = story if story in STORIES else "two sides"
    for side in SIDES:
        p = o.get(f"{side}_picture")
        o[f"{side}_picture"] = wanted(p if isinstance(p, dict) else {"show": p})


def wanted(p: dict) -> dict | None:
    show = str(p.get("show") or "").strip()[:300]
    if not show:
        return None
    who = str(p.get("who") or "").strip()[:60]
    return {"show": show, "articles": searches(p.get("articles"), ARTICLES), "search": searches(p.get("search")),
            "who": who, "scene": "" if who else str(p.get("scene") or "").strip()[:500], "from": str(p.get("from") or "").strip()[:200]}


def searches(v, most: int = SEARCHES) -> list[str]:
    """The words to search with, or the articles to look in, most exact first."""
    v = v if isinstance(v, list) else str(v or "").replace(";", ",").split(",")
    return list(dict.fromkeys(s for x in v if (s := " ".join(str(x).split())[:60])))[:most]


def problems(o: dict, i: int) -> list[str]:
    out = []
    if str(o.get("story") or "").strip().lower() not in STORIES:
        out.append(f"Option {i}: story must be one of {', '.join(STORIES)}.")
    for side in SIDES:
        p = o.get(f"{side}_picture")
        if not (isinstance(p, dict) and str(p.get("show") or "").strip() and (searches(p.get("articles"), ARTICLES) or p.get("who"))):
            out.append(f"Option {i}: {side}_picture needs \"show\" and \"articles\".")
    return out


# ------------------------------------------------------------------ finding them

def find(plan: dict, d: Path, guest: str = "", fetch=None, notes: list | None = None, sides: tuple | list[tuple] = SIDES) -> list[dict]:
    """For each planned cover, the pictures found for its places (left and right, or the one behind them both), best first. sides: the places,
    or a list with those of each cover."""
    each = sides if isinstance(sides, list) else [sides] * len(plan["options"])
    ids = {(i, side): place_id(i, side) for i, mine in enumerate(each, 1) for side in mine}
    places = [{"id": ids[i, side], "hook": o.get("hook") or "", "wide": side == "full", **o[f"{side}_picture"]}
              for i, o in enumerate(plan["options"], 1) for side in each[i - 1] if o.get(f"{side}_picture")]
    got = look(places, d, (guest, cc.host()), fetch, notes=notes) if places else {}
    return [{side: got.get(ids[i, side]) or [] for side in mine} for i, mine in enumerate(each, 1)]


def place_id(n: int, side: str) -> str:
    """"<cover>-<side>-<its own few letters>". The files found are named after it, so a new search never writes over a picture
    that is on a cover now."""
    return f"{n}-{side}-{uuid.uuid4().hex[:6]}"


def clear_old(c: dict) -> None:
    """After new covers are made: the pictures of the covers they replaced go, unless a kept cover needs them. The editor's own pictures
    stay."""
    from . import clip_covers_earlier as earlier
    keep = {Path(x["file"]).name for sup in (c.get("backdrop") or {}).get("support") or [] for side in PLACES for x in sup.get(side) or []}
    keep |= {Path(o[side]["file"]).name for o in c.get("options") or [] for side in PLACES if o.get(side)} | earlier.pictures_in_use(but=c["id"])
    for f in (cc.root() / "work" / c["id"] / "backdrop").glob("s*-*"):
        if f.name.startswith(("story-", "sheet-")) and "-mine-" not in f.name and f.name not in keep:
            f.unlink(missing_ok=True)


def look(places: list[dict], d: Path, here: tuple = (), fetch=None, *, exact: bool = False, quick: bool = False,
         notes: list | None = None) -> dict[str, list[dict]]:
    """Pictures for each place ({"id", "show", "articles", "search", "who"}), best first. here: the people in the conversation.
    exact: the editor asked for this very picture, so Claude may suggest other places to look but never another picture.
    quick: only what can be found in one go: no picture is made for it.
    notes: gets a plain sentence when the free library couldn't be asked."""
    d.mkdir(parents=True, exist_ok=True)
    lib = _Free(fetch)
    got = {p["id"]: _own(p, d, here) for p in places}
    need = [p for p in places if not got[p["id"]]]
    wide = [bool(p.get("wide")) for p in places]
    another = ANOTHER_THING if all(wide) else f'{ANOTHER}\nFor a "full" place it is this instead: {ANOTHER_THING}' if any(wide) else ANOTHER
    plain = PLAIN + (" It has to be a thing, never a place or an event." if all(wide) else
                     ' For a "full" place it has to be a thing, never a place or an event.' if any(wide) else "")

    want = {p["id"]: p for p in places}

    def make() -> None:
        began = time.monotonic()
        for attempt in range(2):      # a free AI maker's first try is often turned down by the check: one more, if it is quick
            if attempt and time.monotonic() - began > SCENE_TIME / 2:
                return
            still = [p for p in want.values() if not got.get(p["id"]) and not p.get("who") and not _names(p["show"], here)]
            made = _scenes(still, d, f"ai{attempt}")
            if not any(made.values()):
                return
            got.update({k: v for k, v in _check(still, made, d)[0].items() if v})

    # what nobody has photographed is made, if it can be: it tells the story better than a photo of something else (a disco ball for "a packed
    # dance floor"). What is empty even then is looked for again with what Claude suggests, at last as something everybody has photographed
    for i, how in enumerate(("",) if quick else (SAME, "") if exact else (another, plain, "")):
        if i == 1 and not exact:
            make()
            need = [p for p in need if not got.get(p["id"])]
        if not need:
            continue
        with concurrent.futures.ThreadPoolExecutor(4, **stopping.helpers()) as pool:
            # a picture no library has is made while the others are looked for; the check then sees both and takes the one that tells it best
            scenes = [] if quick or how is not another else [p for p in need if p.get("scene") and not p.get("who") and not _names(p["scene"], here)]
            making = pool.submit(_scenes, scenes, d)
            found = dict(zip([p["id"] for p in need], pool.map(lambda p: _photographs(p, d, lib), need)))
            for pid, pics in making.result().items():
                found[pid] = found[pid] + pics
        ok, other = _check(need, found, d, suggest=how)
        got.update({k: v for k, v in ok.items() if v})
        need = [_instead(p, other[p["id"]], here, exact) for p in need if not got.get(p["id"]) and p["id"] in other]
        want.update({p["id"]: p for p in need if want[p["id"]].get("who") and not p.get("who")})
    if exact:
        make()
    if lib.busy and notes is not None and not all(got.get(p["id"]) for p in places):
        notes.append("The free picture library was too busy to answer everything, so trying again later may find more.")
    return _spread(places, got)


def _web(url: str) -> dict:
    from . import reel_broll
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": reel_broll.AGENT}), timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


class _Busy(OSError):
    pass


class _Free:
    """Freely licensed photographs. First the ones in Wikipedia's articles: people chose them to show exactly that subject, and
    they are read directly. Then Wikimedia Commons' search, only to top up: it is often "too busy" and matches every word.
    Both are asked the way they want to be: one question at a time, not too fast, and again after the wait they ask for."""
    _turn = threading.Lock()
    _last = 0.0

    def __init__(self, fetch=None):
        self.fetch, self.known = fetch or _web, {}
        self.busy = False                        # something went unanswered, so more may be found later
        self.searching = True

    def in_articles(self, titles: list[str], wanted: str, wide: bool = False) -> list[dict]:
        """The photographs in these articles, the ones whose description fits best first. wide: only wide ones, and larger."""
        from . import reel_broll
        if not titles:
            return []
        try:
            lead = {"File:" + p["pageimage"].replace("_", " ") for p in self._pages(titles, prop="pageimages", piprop="name")
                    if p.get("pageimage")}
            pages = self._pages(titles, generator="images", gimlimit="max", prop="imageinfo", iiurlwidth="1920" if wide else "1280",
                                iiprop="url|size|mime|extmetadata")
        except _Busy:
            self.busy = True
            return []
        except (OSError, ValueError):
            return []
        return self._usable(pages, wanted, lead, wide)

    def of_person(self, name: str, wanted: str) -> list[dict]:
        """Photos of a well-known person from the library's own album of them (a category; no search needed). It is often sorted
        by year, so a print can show them then and now: the first year's photos and the latest ones, with the year in their title."""
        def album(title: str) -> tuple[list[dict], list[str]]:
            d = self._ask(COMMONS + "?" + urllib.parse.urlencode({
                "action": "query", "format": "json", "formatversion": "2", "generator": "categorymembers", "gcmtitle": title,
                "gcmtype": "file|subcat", "gcmlimit": "100", "prop": "imageinfo", "iiurlwidth": "1280",
                "iiprop": "url|size|mime|extmetadata"}))
            pages = (d.get("query") or {}).get("pages") or []
            return [{**x, "album": title.split(":", 1)[-1]} for x in pages if x.get("imageinfo")], \
                   sorted(x["title"] for x in pages if x.get("ns") == 14)
        try:
            pages, inside = album(f"Category:{name}")
            for x in [x for x in inside if x.lower().endswith("by year")][:1]:
                years = [y for y in album(x)[1] if re.search(r"\b(19|20)\d\d$", y)]
                for y in dict.fromkeys(years[:1] + years[-2:]):
                    pages += album(y)[0]
        except _Busy:
            self.busy = True
            return []
        except (OSError, ValueError):
            return []
        return self._usable(pages, wanted)

    def _usable(self, pages: list[dict], wanted: str, lead: set | tuple = (), wide: bool = False) -> list[dict]:
        """The photographs among these that are large enough and free to use, the ones whose description fits best first."""
        from . import reel_broll
        out = []
        for pg in pages:
            info = (pg.get("imageinfo") or [{}])[0]
            meta = {k: reel_broll._plain((v or {}).get("value", "")) for k, v in (info.get("extmetadata") or {}).items()
                    if isinstance((v or {}).get("value"), str)}
            size = int(info.get("width") or 0), int(info.get("height") or 0)
            if (info.get("mime") != "image/jpeg" or min(size) < MIN_SIDE or wide and (size[0] < MIN_WIDE or size[0] < size[1])
                    or not reel_broll.FREE.match(meta.get("LicenseShortName", ""))):
                continue                                         # drawings, maps and logos are almost never JPEGs
            # what people filed it under says what is in it, even when the description doesn't ("Handy record of the sunset")
            filed = str(((info.get("extmetadata") or {}).get("Categories") or {}).get("value") or "")   # whole: meta is cut short
            filed = " ".join(x for x in filed.split("|") if not HOUSEKEEPING.match(x))
            fits = len(_stems(f"{pg['title']} {meta.get('ImageDescription', '')} {filed}") & _stems(wanted)) + 0.5 * (pg["title"] in lead)
            out.append((fits, {"source": "wikipedia", "url": info.get("thumburl") or info.get("url"), "type": "image",
                               "credit": {"title": re.sub(r"^File:|\.\w+$", "", pg["title"]) + (f" (album: {pg['album']})" if pg.get("album") else ""), "author": meta.get("Artist") or "unknown",
                                          "license": meta["LicenseShortName"], "url": info.get("descriptionurl") or ""}}))
        return [x for _, x in sorted(out, key=lambda r: -r[0])][:PER_PLACE]

    def by_search(self, words: str) -> list[dict]:
        from . import reel_broll
        if words not in self.known:
            self.known[words] = reel_broll.from_commons(words + NOT_PHOTOS, "image", self._search) if self.searching else []
        return self.known[words]

    def _search(self, url: str) -> dict:
        try:
            return self._ask(url)
        except _Busy:
            self.busy, self.searching = True, False                 # it said no twice: no more searches this time
            raise

    def _pages(self, titles: list[str], **more) -> list[dict]:
        """What Wikipedia says about these titles. It answers for 50 pictures at a time, and a long article has more."""
        out, rest = {}, {}
        for _ in range(4):
            d = self._ask(WIKIPEDIA + "?" + urllib.parse.urlencode({"action": "query", "format": "json", "formatversion": "2",
                                                                    "redirects": "1", "titles": "|".join(titles), **more, **rest}))
            for pg in (d.get("query") or {}).get("pages") or []:
                out[pg.get("title") or ""] = {**out.get(pg.get("title") or "", {}), **pg}
            rest = d.get("continue") or {}
            if not rest:
                break
        return list(out.values())

    def _ask(self, url: str) -> dict:
        with _Free._turn:
            for again in (True, False):
                stopping.sleep(max(0.0, _Free._last + PAUSE - time.monotonic()))
                wait = 3
                try:
                    d = self.fetch(url)
                    if "error" not in d:
                        return d
                except urllib.error.HTTPError as e:
                    if e.code != 429 and e.code < 500:
                        raise
                    asked = e.headers.get("retry-after") or ""
                    wait = min(60, int(asked) + 1) if asked.isdigit() else wait
                finally:
                    _Free._last = time.monotonic()
                if again:
                    stopping.sleep(wait)
        raise _Busy("the free picture library is too busy")


def _stems(text: str) -> set[str]:
    """The first letters of each longer word, so "kneading" meets "kneaded"."""
    return {w[:5] for w in re.findall(r"[a-z]{4,}", text.lower())}


def _names(text: str, people: tuple) -> bool:
    """Whether a picture's description names one of these people: AI never draws a real person."""
    low = text.lower()
    return any(len(w) > 3 and w in low for name in people for w in (name or "").lower().split())


def _instead(p: dict, other: dict, here: tuple, exact: bool) -> dict:
    """A place with what Claude suggests to look for instead. When nobody has a photo of the person it named, it becomes a place for a thing:
    that can be made, too, which a real person never is."""
    new = {**p, **{f: v for f, v in other.items() if f != "who" and (f != "show" or not exact)}}
    who = other.get("who") or ""
    if who and other.get("show") and not exact and not _names(who, here):          # somebody else whom everybody knows
        new.update(who=who, scene="")
    elif p.get("who") and other.get("show") and not exact and not _names(other["show"], (p["who"], *here)):
        new.update(who="", scene="")
    return new


def _own(p: dict, d: Path, here: tuple) -> list[dict]:
    """A named person's photos from their own folder. Not for the guest or Himeesh: their folders hold the photos of this
    conversation, not the younger or on-stage picture the story needs."""
    who = (p.get("who") or "").lower()
    if not who or who in {(x or "").lower() for x in here}:
        return []
    folder = next((x for x in cc.photos_dir().iterdir() if x.is_dir() and x.name.lower() == who), None)
    files = sorted(x for x in folder.iterdir() if x.suffix.lower() in cc.PHOTO and not x.name.startswith(".")) if folder else []
    out = []
    for j, f in enumerate(files[:PER_PLACE]):
        dest = d / f"story-{p['id']}-own{j}.jpg"
        if cc._save_picture(None, f, dest):
            out.append({"file": cc._rel(dest if dest.exists() else dest.with_suffix(".png")), "source": "folder", "show": p["show"],
                        "credit": {"title": f.stem, "author": "the show's own folder", "license": ""}})
    return out


def _photographs(p: dict, d: Path, lib: _Free) -> list[dict]:
    """Real photographs that might show it: the show's library, stock tools that are switched on, Wikipedia's articles, and a
    search of Wikimedia Commons when those have little. The sources take turns, so Claude sees some of each."""
    from . import reel_broll
    who, words = [p["who"]] if p.get("who") else [], searches(p.get("search"))
    rows = [[x for x in reel_broll.from_library(q) if x["type"] == "image"] + reel_broll.from_tools(q, "image", None)
            for q in who + words]
    if who:
        rows.append(lib.of_person(p["who"], p["show"]))
    wide = bool(p.get("wide")) and not who               # a person may stand on an upright photo too: only their head and shoulders are drawn large
    rows.append(lib.in_articles((who + searches(p.get("articles"), ARTICLES))[:ARTICLES], f"{p['show']} {' '.join(words)}", wide))
    for q in who + words or [p["show"][:60]]:
        if sum(map(len, rows)) >= ENOUGH:
            break
        rows.append(lib.by_search(q))
    turns = [row[k] for k in range(max(map(len, rows))) for row in rows if k < len(row)]
    out, seen, tag = [], set(), uuid.uuid4().hex[:4]
    is_them = clip_covers_stills.shows(p["who"]) if who else None
    for x in turns:
        stopping.check()
        key = x.get("file") or (x.get("credit") or {}).get("url") or x.get("url")
        if key in seen or len(out) >= PER_PLACE:
            continue
        seen.add(key)
        dest = d / f"story-{p['id']}-{tag}{len(seen)}.jpg"
        own = x.get("source") == "library"
        if not cc._save_picture(None if own else x.get("url"), Path(x["file"]) if own else None, dest):
            continue
        dest = dest if dest.exists() else dest.with_suffix(".png")
        if not _big(dest, wide) or is_them and not is_them(dest):       # the title says it is them; the face has to agree
            dest.unlink(missing_ok=True)
            continue
        out.append({"file": cc._rel(dest), "credit": x.get("credit") or {}, "source": x["source"], "show": p["show"]})
    return out


def _scenes(places: list[dict], d: Path, tag: str = "scene") -> dict[str, list[dict]]:
    """Pictures made with AI, one after the other for as long as there is time, one for each cover first: the exact one Claude described
    ("scene"), else what the place wants."""
    end, out, had = time.monotonic() + SCENE_TIME, {}, set()
    for p in sorted(places, key=lambda p: (p["id"].split("-")[0] in had, had.add(p["id"].split("-")[0]))[0]):
        if time.monotonic() > end:
            break
        out[p["id"]] = _made({**p, "show": p.get("scene") or p["show"]}, d, tag)
    return out


def _made(p: dict, d: Path, tag: str) -> list[dict]:
    """An AI picture of it, when an AI picture tool is switched on. Never of a real person."""
    from . import tools
    for tid in tools.ready("ai_image"):
        stopping.check()
        dest = d / f"story-{p['id']}-{tag}.png"
        got = tools.make_image(tid, p["show"], dest, "16:9" if p.get("wide") else "4:3")
        if got and _big(dest, bool(p.get("wide"))):
            return [{"file": cc._rel(dest), "source": "ai", "show": p["show"],
                     "credit": {"title": p["show"][:80], "author": tools.one(tid)["name"], "license": f"AI-made, about ${got['cost']:.2f}"}}]
        dest.unlink(missing_ok=True)
    return []


def _big(f: Path, wide: bool = False) -> bool:
    try:
        with Image.open(f) as im:
            return min(im.size) >= MIN_SIDE and (not wide or im.width >= MIN_WIDE and im.width >= im.height)
    except OSError:
        return False


SMALL = "They sit small at the bottom, between the guest and the host, and tell the clip's story."
LARGE = """A picture for a "full" place fills the whole thumbnail behind the guest and the host and tells the clip's story with the
headline. Their heads cover its left and right third and the words its lower third, so its main thing is moved into the gap between them and
drawn large there: what counts is that ONE thing or one small scene stands out, complete and not cut off by the edge of the picture. Ordinary people
in it are fine from behind, in shadow or out of focus, and a real place when that is what is wanted. When a real person is named: that person alone,
close, sharp and well lit, recognised at one look: the face towards the camera or half turned, both eyes to be seen, nothing in front of it (a
microphone, a hand), not looking up, their whole head in the picture, on a stage or in front of a plain, preferably dark background. A white wall or a sponsors' wall with
logos behind them is a no here, because it would fill the thumbnail; "at" is then the box around their
head and shoulders. For every approved picture of a "full" place give in "at" the box
around that main thing (all of it: the three glasses, not one), as shares of that picture from 0 to 1: x and y of its top left corner, then its
width and height."""
CHECK_PROMPT = """You check pictures before they go on a YouTube thumbnail of a podcast clip. {where} Open each sheet below with Read: it
shows the pictures found for one place, cropped as they would be on the thumbnail, each above its file name.

{places}

Approve a picture ONLY if all of these are true:
1. It plainly shows what its place wants: someone who sees it for half a second gets it. Go by the subject, not the
   details: one glass of whisky instead of three, or on a table instead of a counter, is fine. Another subject, or
   something that only shares a word with it, is a no. The titles say what each photo really is: when a place, building or
   event is named, the title must not say it is another one (a trail in Finland can't stand for Canada). And it must fit
   the time of the story: no phone or computer from fifteen years ago for something recent.
2. It is a real photograph, or looks exactly like one: not a drawing, map, chart, logo, poster, screenshot or document.
3. It is CLEAR and strong when small: one main subject, sharp and in focus, well lit, not tiny in a busy picture. No AI
   glitches (warped hands, melted faces, garbled shapes) and no watermark. The small pale star in the lower right corner of a made
   picture is no reason to say no: it is never seen on the thumbnail.
4. Nothing in it could embarrass the show: no political rallies, party flags, uniforms, weapons, war, violence, blood, hate
   symbols, nudity or brand names (the brand a place asks for is fine), and no large readable text (the small print of a newspaper is fine). No holy book,
   shrine or symbol of a faith unless the place asks for exactly that one: a Bible is not "an open book".
5. People: where a place names a real person, it must be a real photo of that person; go by its title, not by the
   face. It has to show the occasion the place asks for (on a stage, with an award, years ago): just another picture of the guest's face
   is a no, because their face is on the thumbnail already. Large and clear on their own is best; on a small print the sponsors' wall behind them at an event is fine. Anywhere else there are no recognisable faces (from behind, far away or out of focus is fine): a stranger's face
   must never stand for the story.

Within each place, put the best picture first: the one that tells this part of the story most exactly to someone who sees it for half a
second. A made picture that shows exactly what is wanted goes before a real photo that only comes close (a bus's dashboard for a car's
steering wheel held in two hands); when both show it equally well, the real photo goes first.
{suggest}Files: {files}

Answer with JSON only: {{"approved": ["<file name>", ...]{answer}}} (an empty list if none pass)."""

SUGGEST = """For every place where nothing passes, or nothing was found, say in "other" what to look for instead. {how}
Give "articles", 3 to 5 other English Wikipedia articles whose own photos would show it (exact titles), and "search", 2
other searches of 1 or 2 plain English nouns. Those already tried found nothing, so don't repeat them.
"""
ANOTHER = """That picture is
not there, so choose ANOTHER one that tells the same part of the story and surely has good free photos: a plain object,
place or scene with a well-illustrated article of its own. Counts, arrangements, words on paper and rare moments can't be
found. If it was to be a photo of a real person, choose the thing or place that moment was about, with nobody in it. Never a symbol: a viewer has to get it at one look. Say in "show" what is in it."""
ANOTHER_THING = """That picture is
not there, so choose ANOTHER thing that tells the same part of the story and surely has good free photos: an object, or a row of the
same object, or a famous place, large and colourful, with a well-illustrated article of its own. It must be the very thing the words talk about, never
a symbol for it or something one has to explain. Another person nearly everyone in India knows only when the words are plainly about people like them: then their full name goes in "who". Say
in "show" what is in it."""
PLAIN = """Twice now nothing good was found. Choose the plainest everyday thing that has to do with this part of the story and that
thousands of people have photographed: a notebook, a microphone, a car, a railway station, a wedding stage. Say in "show" what is in it."""
SAME = """It must stay the
very same picture: the editor asked for it."""


def _check(places: list[dict], found: dict, d: Path, suggest: str = "") -> tuple[dict[str, list[dict]], dict[str, dict]]:
    """Claude looks at everything found, in one go, and keeps what shows the right thing, is clear and is safe to use. If the
    check can't run, nothing is kept. suggest: how to look again. Returns (the good ones for each place, what to look for
    instead in places without one)."""
    items = {Path(x["file"]).name: (p["id"], x) for p in places for x in found.get(p["id"]) or []}
    if not items:
        return {}, {}
    lines = []
    for p in places:
        who = f" It must be a real photo of {p['who']}." if p.get("who") else ""
        if found.get(p["id"]):
            who += " Titles: " + "; ".join(f"{Path(x['file']).name} = {(x['credit'].get('title') or 'unknown')[:100]!r}" for x in found[p["id"]]) + "."
        if found.get(p["id"]):
            sheet = _sheet(found[p["id"]], d / f"sheet-{p['id']}.jpg", bool(p.get("wide")))
            best = f" Best of all: {p['scene']}." if p.get("scene") else ""
            lines.append(f"- Place {p['id']}: {sheet.name}. Wanted: {p['show']}.{best}{who}")
        elif suggest:
            lines.append(f"- Place {p['id']}: nothing was found. Wanted: {p['show']}.{who}")
        if suggest:
            lines[-1] += f" Looked in: {', '.join(searches(p.get('articles'), ARTICLES) + searches(p.get('search'))) or p.get('who')}."
            if p.get("hook"):
                lines[-1] += f" The thumbnail says: {p['hook']!r}. In the clip: {p.get('from')!r}."
    where = " ".join([SMALL] * any(not p.get("wide") for p in places) + [LARGE] * any(bool(p.get("wide")) for p in places))
    wide = {p["id"] for p in places if p.get("wide")}
    text = CHECK_PROMPT.format(where=where, places="\n".join(lines), files=", ".join(items), suggest=SUGGEST.format(how=suggest) if suggest else "",
                               answer=(', "at": {"<file name>": [0.3, 0.2, 0.4, 0.5]}' if wide else "")
                               + (', "other": {"<place>": {"articles": ["..."], "search": ["..."], "show": "...", "who": ""}}' if suggest else ""))
    try:
        reply = cc._json(cc._ask(d, text))
    except cc.CoverProblem:
        reply = {}
    ok = [n for n in dict.fromkeys(str(x) for x in _list(reply.get("approved"))) if n in items]
    out: dict[str, list[dict]] = {p["id"]: [] for p in places}
    at = reply.get("at") if isinstance(reply.get("at"), dict) else {}
    for n in ok:
        pid, x = items[n]
        out[pid].append({**x, "at": box} if pid in wide and (box := _box(at.get(n))) else x)
    for n, (_, x) in items.items():
        if n not in ok:
            (cc.root() / x["file"]).unlink(missing_ok=True)
    other = {}
    for pid, x in (reply.get("other") or {}).items() if isinstance(reply.get("other"), dict) else ():
        if pid in out and not out[pid] and isinstance(x, dict) and searches(x.get("articles"), ARTICLES) + searches(x.get("search")):
            show = str(x.get("show") or "").strip()[:300]
            who = str(x.get("who") or "").strip()[:60]
            other[pid] = {"articles": searches(x.get("articles"), ARTICLES), "search": searches(x.get("search")), **({"show": show} if show else {}),
                          **({"who": who} if who else {})}
    return out, other


def _box(v) -> list | None:
    """Where the main thing is on a picture (x, y, width, height, as shares of it), or None when that makes no sense."""
    try:
        x, y, w, h = (float(n) for n in v)
    except (TypeError, ValueError):
        return None
    if not (0 <= x < 1 and 0 <= y < 1 and 0.04 <= w <= 1.01 and 0.04 <= h <= 1.01 and x + w <= 1.03 and y + h <= 1.03):
        return None
    return [round(n, 3) for n in (x, y, min(w, 1 - x), min(h, 1 - y))]


def _list(v) -> list:
    return v if isinstance(v, list) else []


def _sheet(items: list[dict], dest: Path, wide: bool = False) -> Path:
    """The pictures for one place side by side, each cropped as it would be on the thumbnail (a wide one whole), above its file name."""
    w, h = WIDE_CELL if wide else CELL
    across = 2 if len(items) <= 4 else 3
    rows = -(-len(items) // across)
    sheet = Image.new("RGB", (w * min(across, len(items)), (h + 40) * rows), (255, 255, 255))
    draw = ImageDraw.Draw(sheet)
    for i, x in enumerate(items):
        px, py = (i % across) * w, (i // across) * (h + 40)
        try:
            if wide:
                im = ImageOps.contain(ImageOps.exif_transpose(Image.open(cc.root() / x["file"])).convert("RGB"), (w - 8, h))
            else:
                im = card_crop(cc.root() / x["file"], w - 8, h)
        except OSError:
            continue
        sheet.paste(im, (px + 4, py))
        draw.text((px + 8, py + h + 4), Path(x["file"]).name, font=cc.font("Inter", 24, "Medium"), fill=(0, 0, 0))
    sheet.save(dest, quality=88)
    return dest


def _spread(places: list[dict], got: dict) -> dict[str, list[dict]]:
    """A different photograph for every place where there are enough, and never the same one twice on one cover."""
    used: set = set()
    here: dict[str, set] = {}
    out = {}
    for p in places:
        cover = p["id"].split("-")[0]
        mine = [x for x in got.get(p["id"]) or [] if _same(x) not in here.get(cover, set())]
        mine.sort(key=lambda x: _same(x) in used)             # keeps the order otherwise
        if mine:
            used.add(_same(mine[0]))
            here.setdefault(cover, set()).add(_same(mine[0]))
        out[p["id"]] = mine
    return out


def _same(x: dict) -> str:
    return (x.get("credit") or {}).get("url") or x["file"]


# ------------------------------------------------------------------ the editor's choices

def _side(side: str) -> str:
    if side not in PLACES:
        raise cc.CoverProblem("That is the left or the right picture, or the one behind them both.")
    return side


def swap(cid: str, n: int, side: str) -> dict:
    """The next picture found for this place; past the last one, the place is left empty. Nothing else changes."""
    _side(side)
    with cc._lock:
        st, c = cc._editable(cid)
        o = cc._opt(c, n)
        pics = _found(c, n, side)
        if not pics:
            raise cc.CoverProblem("No picture was found for this place. Put in your own.")
        files = [x["file"] for x in pics]
        cur = (o.get(side) or {}).get("file")
        i = files.index(cur) + 1 if cur in files else 0
        old = o.get(side)
        o[side] = pics[i] if i < len(pics) else None
        cc.save(st)
    cc.draw_option(cid, n)
    _changed(c, o, old, o[side], "")
    return cc.get(cid)


def put(cid: str, n: int, side: str, data: bytes, name: str = "") -> dict:
    """The editor's own picture in this place, used as it is."""
    _side(side)
    im = opened(data)
    d = cc.root() / "work" / cid / "backdrop"
    d.mkdir(parents=True, exist_ok=True)
    dest = d / f"story-{n}-{side}-mine-{hashlib.sha1(data).hexdigest()[:8]}.jpg"
    small = min(im.size)
    im = im.convert("RGB")
    im.thumbnail((2400, 2400), Image.LANCZOS)
    im.save(dest, quality=94)
    with cc._lock:
        st, c = cc._editable(cid)
        o = cc._opt(c, n)
        pic = {"file": cc._rel(dest), "source": "own", "show": Path(name).stem[:80],
               "credit": {"title": Path(name).stem[:80], "author": "added by the editor", "license": ""}}
        sup = (c.setdefault("backdrop", {}) or {}).setdefault("support", [])
        while len(sup) < n:
            sup.append({"left": [], "right": []})
        sup[n - 1][side] = [pic] + [x for x in sup[n - 1].get(side) or [] if x["file"] != pic["file"]]
        o.setdefault("left", None)
        o.setdefault("right", None)
        old = o.get(side)
        o[side] = pic
        if small < MIN_SIDE:
            c["message"] = (f"Cover {n} has your {'picture' if side == 'full' else side + ' picture'}. It is small ({small} pixels on its short side), so it looks "
                            "soft in 4K: a bigger copy will look sharper.")
        cc.save(st)
    cc.draw_option(cid, n)
    _changed(c, o, old, pic, " of their own")
    return cc.get(cid)


def _changed(c: dict, o: dict, old: dict | None, new: dict | None, own: str) -> None:
    from . import clip_covers_learning as learning
    learning.note(f'For the words "{o.get("hook")}", ' + (f'put in a picture{own} ("{new.get("show") or ""}")' if new else "took the picture off")
                  + (f' instead of "{old.get("show") or ""}"' if old else ""), c["name"])


def opened(data: bytes) -> Image.Image:
    if len(data) > MAX_UPLOAD:
        raise cc.CoverProblem("That picture is over 40 MB. Save a smaller copy and try again.")
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
        return ImageOps.exif_transpose(im)
    except Exception:  # noqa: BLE001 - whatever is wrong with the file, the editor needs a file that opens
        raise cc.CoverProblem("That file can't be opened as a picture here. Save it as JPG or PNG and try again.") from None


def _found(c: dict, n: int, side: str) -> list[dict]:
    sup = (c.get("backdrop") or {}).get("support") or []
    return (sup[n - 1].get(side) or []) if 0 < n <= len(sup) else []

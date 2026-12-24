"""How the names on a thumbnail are really spelled.

Since 2026-12-24 a headline names the thing the clip is about, in letters as large as they come. The transcript only has what the name
sounds like, and Claude writes it the way it might be spelled: Sharry Mann's song “Aate Di Chiri” came out as “Aate Di Chidi”, which is a
film. So songs are looked up in Apple's public music catalogue, and films, shows, books, people and places in Wikipedia. Both are free and
need no key; all they get is the name (and who made it). What they don't know stays as it was planned."""
from __future__ import annotations

import difflib
import json
import re
import urllib.parse
import urllib.request

from . import clip_covers as cc

APPLE = "https://itunes.apple.com/search?"
WIKIPEDIA = "https://en.wikipedia.org/w/api.php?"
SONGS = ("song", "album", "music")
LIKE = {True: 0.72, False: 0.82}       # how alike two spellings have to be: less for a song when its singer is known


def _web(url: str) -> dict:
    from . import reel_broll
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": reel_broll.AGENT}), timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def _bare(title: str) -> str:
    """A title without what a catalogue adds: "3 Peg (From ...)", "Sultan (2016 film)", "Pind - Single"."""
    return re.sub(r"\s*(\(.*?\)|\[.*?\]|\s-\s.*)\s*", " ", title or "").strip()


def _alike(a: str, b: str) -> float:
    a, b = (re.sub(r"[^\w]", "", x.lower()) for x in (a, b))
    return difflib.SequenceMatcher(None, a, b).ratio() if a and b else 0.0


def _best(name: str, titles: list[str], least: float) -> str:
    got = max((t for t in map(_bare, titles) if t), key=lambda t: _alike(name, t), default="")
    return got if got and _alike(name, got) >= least else ""


def spelled(name: str, what: str = "", by: str = "", fetch=None) -> str:
    """The name as it is really spelled, or as it was given when nobody knows it."""
    fetch = fetch or _web
    try:
        if (what or "").lower() in SONGS:
            got = fetch(APPLE + urllib.parse.urlencode({"term": by or name, "entity": "song", "country": "in", "limit": 200}))
            titles = [str(x.get("trackName") or "") for x in got.get("results") or [] if isinstance(x, dict)]
        else:
            got = fetch(WIKIPEDIA + urllib.parse.urlencode({"action": "query", "list": "search", "srsearch": name, "srlimit": 6, "format": "json"}))
            titles = [str(x.get("title") or "") for x in ((got.get("query") or {}).get("search") or []) if isinstance(x, dict)]
    except Exception:  # noqa: BLE001 - no internet, or the catalogue is busy: the planned spelling stays
        return name
    return _best(name, titles, LIKE[bool(by)]) or name


def put_right(plan: dict, typed=(), fetch=None) -> list[str]:
    """The names in the planned headlines, spelled as they really are. typed: numbers of the options whose words the editor wrote: those
    are never touched. Returns the names on the covers, for the editor to check."""
    known = {}
    for x in plan.get("names") or []:
        if isinstance(x, dict) and 2 < len(str(x.get("name") or "").strip()) <= 60:
            name = str(x["name"]).strip().strip("“”\"'")
            known.setdefault(name, x)
    used = []
    for name, x in list(known.items())[:6]:
        inside = [o for n, o in enumerate(plan.get("options") or [], 1) if n not in typed and name.lower() in str(o.get("hook") or "").lower()]
        if not inside:
            continue
        real = spelled(name, str(x.get("what") or ""), str(x.get("by") or ""), fetch)
        for o in inside:
            for f in ("hook", "accent"):
                o[f] = _swap(str(o.get(f) or ""), name, real)
            o["lines"] = [_swap(str(v), name, real) for v in o.get("lines") or []] if isinstance(o.get("lines"), list) else []
        used.append(real)
    return used


def as_checked(text: str, checked: list[str]) -> str:
    """New words with the names in quote marks spelled the way they were checked for this clip."""
    def one(m):
        best = max(checked or [], key=lambda n: _alike(n, m.group(1)), default="")
        return f"“{best}”" if best and _alike(best, m.group(1)) >= LIKE[True] else m.group(0)
    return re.sub(r"“([^”]+)”", one, text)


def _swap(text: str, name: str, real: str) -> str:
    return re.sub(re.escape(name), lambda _: real, text, flags=re.I) if real != name else text


def reminder(names: list[str]) -> str:
    """Names can only be checked by someone who knows them."""
    return f" Check how {'this name is' if len(names) == 1 else 'these names are'} spelled: {cc._and([f'“{n}”' for n in names])}." if names else ""

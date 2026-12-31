"""One shared Podcast Brain for the team's computers. Shashank, 2026-12-31: "everything that [Sakshi] does, [Swaroop] does, or I do ... it appears in all three of us".

A private folder in the office Google Drive, reached through Google Drive for desktop. Each computer goes on working on its own files; this copies what is new
there and takes in what the others put there. The design and the reasons: docs/superpowers/specs/2026-12-31-shared-podcast-brain-design.md. The rules that keep work safe:
- a computer writes only its own folder, computers/<id>/, so Google Drive never has two versions of one file to choose from;
- nothing is gone because it is missing. Only a Delete (gone) takes something away, and a change made elsewhere at the same time wins over it;
- when two people changed the same thing, every computer joins the two by the same rule. A carousel keeps the versions of both;
- a thing is taken in only when all its files are here and whole, and never while it is being worked on;
- sign-ins, keys, settings and source videos are never read here: each kind below names exactly the files it shares.

Off until somebody presses Connect. The connection is in data/shared.json, what this computer has seen in data/shared-seen.json."""
from __future__ import annotations

import contextlib
import datetime
import hashlib
import json
import os
import re
import shutil
import string
import threading
import time
import traceback
import uuid
from pathlib import Path, PurePosixPath

from . import carousels as ce
from . import clip_covers as cc
from . import clip_covers_learning as learning
from . import clip_drive_photos
from . import config

NAME = "Podcast Brain shared"            # the folder in Google Drive
FORMAT = 1                               # of the records; a computer with an older Podcast Brain leaves newer ones alone
EVERY = 15                               # seconds between two looks
KEEP_DAYS = 30                           # how long something deleted can be brought back
PICTURE = (".png", ".jpg", ".jpeg", ".webp")
_round = threading.Lock()
_files = threading.RLock()               # the small files in data/
_now: dict = {"problem": "", "at": "", "waiting": 0, "seen": None}
_started = False


class SharingProblem(cc.CoverProblem):
    pass


# ------------------------------------------------------------------ what this computer keeps about it

def _data() -> Path:
    from .engine import settings
    d = settings.path().parent
    d.mkdir(parents=True, exist_ok=True)
    return d


def _read(p: Path, empty):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return empty
    except (OSError, ValueError):
        return empty


def _write(p: Path, d) -> None:
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    cc._when_free(lambda: tmp.replace(p))


def connection() -> dict:
    return _read(_data() / "shared.json", {})


def on() -> bool:
    return bool(connection().get("on"))


def me() -> str:
    """This computer's id among the team's, or "" when it isn't connected."""
    c = connection()
    return c.get("id", "") if c.get("on") else ""


def _seen() -> dict:
    d = _read(_data() / "shared-seen.json", {})
    return {"items": {}, "hashes": {}, "unused": {}, "cleaned": "", **d}


def gone(kind: str, xid: str) -> None:
    """Somebody deleted this here. Told to the others on the next look. Called right after it was taken off the page."""
    if not connection():
        return
    with _files:
        p = _data() / "shared-gone.json"
        _write(p, [*_read(p, []), [kind, xid]])


def _pending() -> list:
    with _files:
        return _read(_data() / "shared-gone.json", [])


def _told(some: list) -> None:
    with _files:
        p = _data() / "shared-gone.json"
        _write(p, [x for x in _read(p, []) if x not in some])


def _json(x):
    return json.loads(json.dumps(x, ensure_ascii=False))


def _digest(*x) -> str:
    return hashlib.sha256(json.dumps(x, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


# ------------------------------------------------------------------ files, by what is in them

def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for part in iter(lambda: f.read(1 << 20), b""):
            h.update(part)
    return h.hexdigest()


class Store:
    """The shared folder as this computer sees it."""

    def __init__(self, con: dict, seen: dict):
        self.root, self.id, self.name = Path(con["folder"]), con["id"], con["name"]
        self.mine, self.hashes = self.root / "computers" / self.id, seen["hashes"]

    def others(self) -> list[Path]:
        return sorted(d for d in (self.root / "computers").iterdir() if d.is_dir() and d.name != self.id)

    def hash(self, p: Path) -> str:
        """A file's name in the store: its SHA-256 and its ending. Remembered until the file changes."""
        s, key = p.stat(), str(p)
        known = self.hashes.get(key)
        if known and known[:2] == [s.st_size, s.st_mtime_ns]:
            return known[2]
        name = _sha(p) + p.suffix.lower()
        self.hashes[key] = [s.st_size, s.st_mtime_ns, name]
        return name

    def find(self, name: str) -> Path | None:
        if not re.fullmatch(r"[0-9a-f]{64}\.[a-z0-9]{2,5}", name):
            return None
        return next((f for d in [self.mine, *self.others()] if (f := d / "files" / name[:2] / name).is_file()), None)

    def add(self, name: str, src: Path) -> None:
        if self.find(name):
            return
        dest = self.mine / "files" / name[:2] / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_name(dest.name + ".part")
        shutil.copyfile(src, part)
        if _sha(part) != name.split(".")[0]:             # it was being drawn again just now: the next look takes the new one
            part.unlink(missing_ok=True)
            raise _Later
        part.replace(dest)

    def fetch(self, name: str) -> Path | None:
        """A whole copy on this computer, or None while Google Drive is still bringing it."""
        there = self.find(name)
        if not there:
            return None
        tmp = _data() / "shared-tmp"
        tmp.mkdir(exist_ok=True)
        got = tmp / name
        try:
            if not (got.is_file() and _sha(got) == name.split(".")[0]):
                shutil.copyfile(there, got)
            return got if _sha(got) == name.split(".")[0] else None
        except OSError:
            return None


class _Later(Exception):
    """Not now: it is being worked on, or something it needs isn't here yet."""


class _Keep(Exception):
    """Somebody here still uses it, so it isn't deleted."""


class _Drop(Exception):
    """The team deleted it here for good (a wrong preference), so it doesn't come back."""


# ------------------------------------------------------------------ the kinds of things that are shared

class Kind:
    name = ""
    restores = True                      # missing here without a Delete: brought back

    def lock(self):
        return contextlib.nullcontext()

    def read(self, store: Store, items: dict) -> tuple[dict, set]:
        """What is here and finished: {id: (data, {name of the file here: Path})}, and the ids of everything that is here."""
        raise NotImplementedError

    def put(self, xid: str, rec: dict, got: dict[str, Path], store: Store) -> None:
        raise NotImplementedError

    def drop(self, xid: str) -> None:
        raise NotImplementedError

    def at(self, xid: str, rel: str) -> Path | None:
        """Where that file is on this computer, to see whether it is here already."""
        return None

    def merge(self, a: dict, b: dict) -> dict:
        """Two people changed it. a is the later one. The same answer on every computer."""
        return {"data": a["data"], "files": a["files"]}


def _place(got: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".tmp")
    shutil.copyfile(got, tmp)
    cc._when_free(lambda: tmp.replace(dest))


LOCAL = {"status", "message", "trouble", "was", "todo", "faces", "asks", "folder"}    # how things stand on this computer, not what the carousel is
RESTS = {"ready", "failed", "new"}


class _Engine(Kind):
    """The three lists in carousels.json."""
    list_, when = "", "added_at"
    ok = r""                             # the files that may be written in work/<id>/

    def lock(self):
        return ce._lock

    def folder(self, xid: str) -> Path:
        return ce.root() / "work" / xid

    def at(self, xid, rel):
        return self.folder(xid) / rel if re.fullmatch(self.ok, rel) else None

    def files(self, x: dict) -> list[str]:
        return []

    def stamp(self, x: dict, store: Store) -> bool:
        if x.get("made_by"):
            return False
        x["made_by"] = store.name
        return True

    def read(self, store, items):
        st = ce.load()
        out, new = {}, False
        for x in st[self.list_]:
            if x["status"] != "ready":
                continue
            new = self.stamp(x, store) or new
            data = _json({k: v for k, v in x.items() if k not in LOCAL})
            out[x["id"]] = (data, {rel: self.folder(x["id"]) / rel for rel in self.files(x)})
        if new:
            ce.save(st)
        return out, {x["id"] for x in st[self.list_]}

    def needs(self, st: dict, x: dict) -> list[tuple[str, str]]:
        return []

    def put(self, xid, rec, got, store):
        st, data = ce.load(), rec["data"]
        x = next((x for x in st[self.list_] if x["id"] == xid), None)
        if x and x["status"] not in RESTS:
            raise _Later
        for kind, need in self.needs(st, data):
            if not any(y["id"] == need for y in st[KINDS[kind].list_]):
                raise _Missing(kind, need)
        for rel, f in got.items():
            _place(f, self.at(xid, rel))
        own = {k: v for k, v in (x or {}).items() if k in LOCAL}
        new = {"status": "ready", "message": "", "trouble": False, **own, **data}
        if new["status"] != "ready":                     # it didn't work out here, but it did there
            new.update(status="ready", message="", trouble=False)
        if x:
            st[self.list_][st[self.list_].index(x)] = new
        else:
            k = next((k for k, y in enumerate(st[self.list_]) if (y.get(self.when) or "") < (new.get(self.when) or "")), len(st[self.list_]))
            st[self.list_].insert(k, new)
        ce.save(st)
        self.after(new, x)

    def after(self, new: dict, old: dict | None) -> None:
        pass

    def used(self, st: dict, x: dict) -> bool:
        return False

    def drop(self, xid):
        st = ce.load()
        x = next((x for x in st[self.list_] if x["id"] == xid), None)
        if not x:
            return
        if x["status"] not in RESTS:
            raise _Later
        if self.used(st, x):
            raise _Keep
        st[self.list_].remove(x)
        ce.save(st)
        shutil.rmtree(self.folder(xid), ignore_errors=True)
        if x.get("folder"):
            shutil.rmtree(ce.saved_dir() / x["folder"], ignore_errors=True)
            ce._drop_empty(ce.saved_dir() / x["folder"].split("/")[0])


class _Missing(_Later):
    """It is made from something that isn't here."""

    def __init__(self, kind: str, xid: str):
        self.kind, self.id = kind, xid


def _union(a: list, b: list) -> list:
    have = {x["id"] for x in a}
    return a + [x for x in b if x["id"] not in have]


class Sources(_Engine):
    name, list_ = "sources", "sources"
    ok = r"transcript\.json|[A-Za-z0-9_-]+\.(png|jpg)|mockups/[A-Za-z0-9_-]+\.jpg"

    def files(self, x):
        some = ["transcript.json", *(f"mockups/{t['id']}.jpg" for t in x.get("topics") or []), *(p["file"] for p in x.get("flat") or [])]
        some += [p[k] for v in (x.get("stills") or {}).values() for p in v for k in ("file", "cut")]
        return [rel for rel in dict.fromkeys(some) if self.at(x["id"], rel)]

    def used(self, st, x):
        return any(x["id"] in k["podcasts"] for k in st["compilations"]) or any(
            c["source"] == x["id"] or any(s.get("sid") == x["id"] for v in c["versions"] for s in v["slides"]) for c in st["carousels"])

    def after(self, new, old):
        if old and old.get("guest") != new.get("guest"):
            for c in ce.load()["carousels"]:
                if c["source"] == new["id"] and c.get("versions"):
                    ce._file_away(c["id"])

    def merge(self, a, b):
        data = {**a["data"], "topics": _union(a["data"].get("topics") or [], b["data"].get("topics") or [])}
        if a["data"].get("flat") or b["data"].get("flat"):
            data["flat"] = _union(a["data"].get("flat") or [], b["data"].get("flat") or [])
        if not data.get("hidden") or not b["data"].get("hidden"):
            data["hidden"] = False                       # on somebody's page: then it is on everybody's
        want = set(self.files({**data, "id": "x"}))
        return {"data": data, "files": {rel: sha for rel, sha in {**b["files"], **a["files"]}.items() if rel in want}}


class Compilations(_Engine):
    name, list_ = "compilations", "compilations"

    def needs(self, st, x):
        return [("sources", sid) for sid in x["podcasts"]]

    def used(self, st, x):
        return any(c["source"] == x["id"] for c in st["carousels"])

    def merge(self, a, b):
        x, y = a["data"], b["data"]
        return {"data": {**x, "podcasts": list(dict.fromkeys([*x["podcasts"], *y["podcasts"]])), "moments": _union(x.get("moments") or [], y.get("moments") or []),
                         "done": {**(y.get("done") or {}), **(x.get("done") or {})}}, "files": {}}


def _which(v: dict) -> str:
    """The same version on two computers. Its number doesn't say so: both call their next one 5."""
    return _digest(v["at"], v["why"], v["slides"])


class Carousels(_Engine):
    name, list_, when = "carousels", "carousels", "made_at"
    ok = r"v\d+/[A-Za-z0-9_-]+\.(png|jpg)|designs/[A-Za-z0-9_-]+\.jpg"

    def stamp(self, x, store):
        new = super().stamp(x, store)
        for v in x.get("versions") or []:
            if not v.get("by"):
                v["by"], new = store.name, True
        return new

    def files(self, x):
        d = self.folder(x["id"])
        some = [f"v{v['n']}/{f.name}" for v in x.get("versions") or [] for f in sorted((d / f"v{v['n']}").glob("*.*")) if f.suffix in PICTURE]
        some += [f"designs/{Path(f).name}" for o in (x.get("designs") or {}).get("options") or [] for f in o.get("files") or []]
        return [rel for rel in some if self.at(x["id"], rel)]

    def needs(self, st, x):
        return [("compilations" if x.get("compile") else "sources", x["source"]), *(("sources", sid) for sid in dict.fromkeys(
            [*(x.get("podcasts") or []), *(s["sid"] for v in x["versions"] for s in v["slides"] if s.get("sid"))]))]

    def after(self, new, old):
        have = {f"v{v['n']}" for v in new["versions"]}
        for d in self.folder(new["id"]).glob("v*"):
            if d.is_dir() and d.name not in have:
                shutil.rmtree(d, ignore_errors=True)
        for v in new["versions"]:                        # fewer slides than what stood under this number before
            want = {Path(rel).name for rel in self.wanted if rel.startswith(f"v{v['n']}/")}
            for f in (self.folder(new["id"]) / f"v{v['n']}").glob("*.*"):
                if want and f.name not in want:
                    f.unlink(missing_ok=True)
        ce._file_away(new["id"])

    def put(self, xid, rec, got, store):
        self.wanted = set(rec["files"])
        super().put(xid, rec, got, store)

    def merge(self, a, b):
        """Every version of both, oldest first, numbered again; the newest is the one shown."""
        found = {}
        for side in (a, b):
            for v in side["data"]["versions"]:
                found.setdefault(_which(v), (v, side))
        every = sorted(found.items(), key=lambda kv: (kv[1][0]["at"], kv[1][0]["n"], kv[0]))
        first = min(v["n"] for v, _ in found.values())
        versions, files, shown = [], {}, None
        for n, (key, (v, side)) in enumerate(every, first):
            if n < first + len(every) - ce.VERSIONS:
                continue
            versions.append({**v, "n": n})
            files.update({f"v{n}/{rel.split('/', 1)[1]}": sha for rel, sha in side["files"].items() if rel.startswith(f"v{v['n']}/")})
            if side is a and v["n"] == a["data"]["shown"]:
                shown = n
        files.update({rel: sha for side in (b, a) for rel, sha in side["files"].items() if rel.startswith("designs/")})
        ours, theirs = ({_which(v) for v in side["data"]["versions"]} for side in (a, b))
        if ours - theirs and theirs - ours:              # both made a new one: the newest is shown, whoever's computer was heard first
            shown = versions[-1]["n"]
        return {"data": {**a["data"], "versions": versions, "shown": shown or versions[-1]["n"]}, "files": files}


class _Learned(Kind):
    """What one of the two learning pages holds."""

    def __init__(self, name: str, book):
        self.name, self.book = name, book

    def lock(self):
        return learning._lock

    def change(self, go) -> None:
        d = learning.load(self.book())
        go(d)
        learning._write(d, self.book())                  # not _save: this is no choice of somebody at this computer


class Choices(_Learned):
    restores = False                     # only the newest are kept on each computer

    def read(self, store, items):
        d = learning.load(self.book())
        for x in d["choices"]:
            x.setdefault("by", store.id)
        return {x["id"]: (x, {}) for x in _json(d["choices"])}, {x["id"] for x in d["choices"]}

    def put(self, xid, rec, got, store):
        def go(d):
            d["choices"] = sorted([*(x for x in d["choices"] if x["id"] != xid), rec["data"]], key=lambda x: x["at"])
        self.change(go)

    def drop(self, xid):
        pass

    def merge(self, a, b):
        return {"data": {**a["data"], "new": bool(a["data"].get("new") and b["data"].get("new"))}, "files": {}}


class Preferences(_Learned):
    def read(self, store, items):
        d = learning.load(self.book())
        return {p["id"]: (p, {}) for p in _json(d["preferences"])}, {p["id"] for p in d["preferences"]}

    def put(self, xid, rec, got, store):
        p, text = rec["data"], cc.plain(rec["data"]["text"])
        d = learning.load(self.book())
        if p["by"] == "bot" and text in {cc.plain(x) for x in d["deleted"]}:
            raise _Drop
        twin = next((q for q in d["preferences"] if q["id"] != xid and cc.plain(q["text"]) == text), None)
        if twin and ((twin["by"] == "team") > (p["by"] == "team") or (twin["by"] == p["by"] and twin["id"] < xid)):
            raise _Drop                                  # two of us learned the same thing: one of them stays, the same one everywhere

        def go(d):
            if twin:
                d["preferences"] = [q for q in d["preferences"] if q["id"] != twin["id"]]
            at = next((k for k, q in enumerate(d["preferences"]) if q["id"] == xid), None)
            if at is None:
                d["preferences"] = sorted([*d["preferences"], p], key=lambda q: q["at"])
            else:
                d["preferences"][at] = p
        self.change(go)
        if twin:
            gone(self.name, twin["id"])

    def drop(self, xid):
        self.change(lambda d: d.update(preferences=[p for p in d["preferences"] if p["id"] != xid]))

    def merge(self, a, b):
        x, y = a["data"], b["data"]
        if (y["by"] == "team") > (x["by"] == "team"):    # what the team wrote stands
            x, y = y, x
        return {"data": {**x, "evidence": sorted({*x["evidence"], *y["evidence"]})[-20:]}, "files": {}}


def never_id(text: str) -> str:
    return hashlib.sha256(cc.plain(text).encode()).hexdigest()[:16]


class Never(_Learned):
    """The sentences the team deleted: they are never learned again, on any computer."""

    def read(self, store, items):
        d = learning.load(self.book())
        out = {}
        for x in d["deleted"]:                           # written two ways it is still one: the words as they are known already
            i = never_id(x)
            out[i] = ((items.get(i) or {}).get("data") or {"text": x}, {})
        return out, set(out)

    def put(self, xid, rec, got, store):
        text, out = cc.plain(rec["data"]["text"]), []

        def go(d):
            d["deleted"] = [*(x for x in d["deleted"] if never_id(x) != xid), rec["data"]["text"]]
            out.extend(p["id"] for p in d["preferences"] if p["by"] == "bot" and cc.plain(p["text"]) == text)
            d["preferences"] = [p for p in d["preferences"] if p["id"] not in out]
        self.change(go)
        for pid in out:
            gone(self.name.replace("never", "preferences"), pid)

    def drop(self, xid):
        self.change(lambda d: d.update(deleted=[x for x in d["deleted"] if never_id(x) != xid]))


def _unknown(name: str | None) -> bool:
    return (name or "").startswith(cc.UNKNOWN)


class Photos(Kind):
    """The photos of Himeesh and of every guest with a name. A guest without one is "Guest of clip 9", and everybody has another clip 9."""
    name, restores = "photos", False

    def lock(self):
        return cc._lock

    def read(self, store, items):
        out, st = {}, cc.load()
        for key, v in st["photos"].items():
            f = cc.root() / v["file"]
            if _unknown(v.get("person")) or _unknown((v.get("still") or {}).get("guest")) or not f.is_file():
                continue
            out[key] = (_json({k: x for k, x in v.items() if k != "file"}), {f"photo{f.suffix.lower()}": f})
        return out, set(st["photos"])

    def at(self, xid, rel):
        v = cc.load()["photos"].get(xid)
        return cc.root() / v["file"] if v else None

    def put(self, xid, rec, got, store):
        st, data = cc.load(), rec["data"]
        person, old = cc.clean_name(data["person"]), st["photos"].get(xid)
        folder = cc.photos_dir() / person / (cc.STILLS if data.get("still") else "")
        have = cc.root() / old["file"] if old else None
        if have and have.is_file():
            dest = folder / have.name
            if have.parent.resolve() != folder.resolve():
                folder.mkdir(parents=True, exist_ok=True)
                if dest.exists():
                    dest = folder / f"{xid}{have.suffix}"
                have.replace(dest)
        else:
            f = next(iter(got.values()), None)
            if not f or f.suffix not in cc.PHOTO:
                raise _Later
            dest = folder / f"{xid}{f.suffix}"
            _place(f, dest)
        st["photos"][xid] = {**data, "person": person, "file": cc._rel(dest)}
        cc.save(st)

    def drop(self, xid):
        v = cc.load()["photos"].get(xid)
        if not v:
            return
        try:
            clip_drive_photos._free(cc.load(), xid)
        except cc.CoverProblem:
            raise _Keep
        clip_drive_photos.away(v)
        st = cc.load()
        st["photos"].pop(xid, None)
        cc.save(st)


class Thumbnails(Kind):
    """The finished ones, to look at and download. Changing one needs its clip, which stays on the computer it is on."""
    name, restores = "thumbnails", False

    def read(self, store, items):
        guests = {Path(f).name: c.get("guest") or "" for c in cc.load()["clips"] for o in c.get("options") or [] for f in ((o.get("saved") or {}).get("files") or {}).values()}
        out = {}
        for f in cc.final_dir().glob("*.jpg"):
            xid = store.hash(f).split(".")[0][:20]
            old = (items.get(xid) or {}).get("data")
            guest = guests.get(f.name, "")
            at = datetime.datetime.fromtimestamp(f.stat().st_mtime, cc.IST).replace(microsecond=0).isoformat()
            out[xid] = (old or {"name": f.name, "guest": "" if _unknown(guest) else guest, "at": at, "made_by": store.name, "by": store.id}, {"thumbnail.jpg": f})
        return out, set(out)

    def at(self, xid, rel):
        return _team_dir() / f"{xid}.jpg"

    def put(self, xid, rec, got, store):
        if rec["data"].get("by") != store.id:
            for f in got.values():
                _place(f, self.at(xid, ""))

    def drop(self, xid):
        self.at(xid, "").unlink(missing_ok=True)


def _team_dir() -> Path:
    return cc.root() / "From the team"


def _covers_book():
    return learning._covers()


KINDS: dict[str, Kind] = {k.name: k for k in (
    Sources(), Compilations(), Carousels(),
    Never("never-carousels", ce.book), Preferences("preferences-carousels", ce.book), Choices("choices-carousels", ce.book),
    Never("never-covers", _covers_book), Preferences("preferences-covers", _covers_book), Choices("choices-covers", _covers_book), Photos(), Thumbnails())}


# ------------------------------------------------------------------ one look

def _covers_all(a: dict, b: dict) -> bool:
    return all(a.get(k, 0) >= n for k, n in b.items())


def _with(r: dict, store: Store, **kw) -> dict:
    """The record after something happened to it at this computer."""
    return {**r, "v": {**r["v"], store.id: r["v"].get(store.id, 0) + 1}, "at": cc.now(), "by": store.id, **kw}


def join(kind: Kind, a: dict, b: dict, store: Store) -> dict:
    """Two records of the same thing that don't know about each other's last change."""
    v = {k: max(a["v"].get(k, 0), b["v"].get(k, 0)) for k in {*a["v"], *b["v"]}}
    a, b = sorted((a, b), key=lambda r: (r["at"], r["by"]), reverse=True)
    if a["gone"] and b["gone"]:
        return {**a, "v": v}
    if a["gone"] or b["gone"]:                           # a change wins over a delete: nothing is lost
        return _with({**(b if a["gone"] else a), "v": v}, store)
    if _digest(a["data"], a["files"]) == _digest(b["data"], b["files"]):
        return {**a, "v": v}
    new = kind.merge(a, b)
    out = {**a, **new, "v": v}
    return out if _digest(new["data"], new["files"]) == _digest(a["data"], a["files"]) else {**_with(out, store), "at": a["at"], "by": a["by"]}


def _mine(kind: Kind, store: Store, items: dict, pending: list) -> set:
    """What changed at this computer, into the records and the shared folder. Gives the ids of everything that is here."""
    with kind.lock():
        here, there = kind.read(store, items)
        todo = {}
        for xid, (data, files) in here.items():
            old, shas = items.get(xid), {}
            for rel, f in files.items():
                if f.is_file():
                    shas[rel] = store.hash(f)
                elif old and rel in old["files"]:        # it should be here: it is brought back, not taken away from everybody
                    shas[rel] = old["files"][rel]
            if isinstance(kind, Carousels) and old:      # a whole version's pictures missing: the same
                lost = {f"v{v['n']}/" for v in data["versions"]} - {rel.split("/")[0] + "/" for rel in shas}
                shas |= {rel: sha for rel, sha in old["files"].items() if any(rel.startswith(x) for x in lost)}
            if old and not old["gone"] and _digest(old["data"], old["files"]) == _digest(data, shas):
                continue
            todo[xid] = (data, shas, {store_name: files[rel] for rel, store_name in shas.items() if rel in files and files[rel].is_file()}, old)
        lost = [x for k, x in pending if k == kind.name and x not in there]
    for xid, (data, shas, some, old) in todo.items():
        try:
            for name, f in some.items():
                store.add(name, f)
        except (_Later, FileNotFoundError):
            continue
        items[xid] = _with(old or {"v": {}}, store, gone="", data=data, files=shas)
    for xid in lost:
        if xid in items and not items[xid]["gone"]:
            items[xid] = _with(items[xid], store, gone=cc.now())
    return there


def _take(kind: Kind, xid: str, r: dict, store: Store, before: dict | None) -> None:
    """Make this computer's own files say what the record says. Raises _Later when that can't be done now."""
    if r["gone"]:
        with kind.lock():
            kind.drop(xid)
        return
    got = {}
    for rel, name in r["files"].items():
        at = kind.at(xid, rel)
        if at is None and isinstance(kind, _Engine):     # not a file this kind has: never written
            raise _Later
        if at and at.is_file() and store.hash(at) == name:
            continue
        f = store.fetch(name)
        if not f:
            raise _Later
        got[rel] = f
    with kind.lock():
        if before is not None:                           # changed at this computer since we looked: join that first
            now = kind.read(store, {xid: before})[0].get(xid)
            if now and _digest(now[0]) != _digest(before["data"]):
                raise _Later
        kind.put(xid, r, got, store)


def _theirs(store: Store) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {k: [] for k in KINDS}
    for d in store.others():
        for k in KINDS:
            p = d / f"records-{k}.json"
            if p.is_file():
                try:
                    x = json.loads(p.read_text(encoding="utf-8"))
                except ValueError:                       # half here: the next look
                    continue
                if x.get("format", 0) > FORMAT:
                    raise SharingProblem("Somebody in the team has a newer Podcast Brain. Update this one, then sharing goes on.")
                out[k].append(x["records"])
    return out


def _signature(store: Store) -> list:
    """Changes whenever there may be something to do."""
    some = [ce.root() / "carousels.json", ce.root() / "learned.json", cc.root() / "learned.json", cc.root() / "covers.json", cc.final_dir(), _data() / "shared-gone.json",
            *(d / f"records-{k}.json" for d in store.others() for k in KINDS)]
    return [f"{p}|{p.stat().st_mtime_ns if p.exists() else 0}" for p in some]


def look(*, always: bool = False) -> dict:
    """Give the others what is new here, and take in what is new there."""
    with _round:
        con = connection()
        if not con.get("on"):
            return {}
        if not Path(con["folder"], "computers").is_dir():
            raise SharingProblem("The shared folder isn't there. Open Google Drive on this computer and check that you are signed in with your office account.")
        seen = _seen()
        store = Store(con, seen)
        store.mine.mkdir(parents=True, exist_ok=True)
        sign = _signature(store)
        if not always and _now["seen"] == [con["id"], sign] and not _now["waiting"]:
            return {}
        if not seen["items"]:                            # nothing seen yet, or that file was lost: go on from what this computer said last
            for k in KINDS:
                seen["items"][k] = (_read(store.mine / f"records-{k}.json", None) or {}).get("records") or {}
        items = {k: seen["items"].setdefault(k, {}) for k in KINDS}
        was = {k: _digest(items[k]) for k in KINDS}
        try:
            waiting = _exchange(store, items)
        finally:
            _write(_data() / "shared-seen.json", seen)
        for k in KINDS:
            p = store.mine / f"records-{k}.json"
            if _digest(items[k]) != was[k] or not p.is_file():
                _write(p, {"format": FORMAT, "records": items[k]})
        _write_if_other(store.mine / "computer.json", {"id": store.id, "name": store.name})
        _clean(store, seen)
        shutil.rmtree(_data() / "shared-tmp", ignore_errors=True)
        _now.update(at=cc.now(), waiting=waiting, seen=[con["id"], sign])
        return {"waiting": waiting}


def _write_if_other(p: Path, d: dict) -> None:
    if _read(p, None) != d:
        _write(p, d)


def _exchange(store: Store, items: dict[str, dict]) -> int:
    pending = _pending()
    there = {k: _mine(kind, store, items[k], pending) for k, kind in KINDS.items()}
    _told(pending)
    theirs, waiting = _theirs(store), 0
    todo: list[tuple[str, str, dict]] = []
    for k, kind in KINDS.items():
        target: dict[str, dict] = {}
        for records in theirs[k]:
            for xid, r in records.items():
                if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", xid):
                    continue
                mine = target.get(xid) or items[k].get(xid)
                if mine is None or not _covers_all(mine["v"], r["v"]):
                    target[xid] = r if mine is None or _covers_all(r["v"], mine["v"]) else join(kind, mine, r, store)
        if kind.restores:
            for xid, r in items[k].items():
                if xid not in there[k] and xid not in target and not r["gone"]:
                    target[xid] = r
        for xid, r in items[k].items():                  # files that went missing here
            if xid in there[k] and xid not in target and not r["gone"] and isinstance(kind, _Engine) and any((p := kind.at(xid, rel)) and not p.is_file() for rel in r["files"]):
                target[xid] = r
        todo += [(k, xid, r) for xid, r in target.items()]
    arrive = [x for x in todo if not x[2]["gone"]]
    leave = [x for x in reversed(todo) if x[2]["gone"]]
    for k, xid, r in arrive + leave:
        kind, old = KINDS[k], items[k].get(xid)
        if not r["gone"] and not r.get("data"):
            continue
        try:
            if not (old and old["gone"] and r["gone"]):
                _take(kind, xid, r, store, old if old and xid in there[k] else None)
            items[k][xid] = r
        except _Keep:
            items[k][xid] = _with({**r, "data": old["data"], "files": old["files"]} if old else r, store, gone="")
        except _Drop:
            items[k][xid] = _with(r, store, gone=cc.now())
        except _Missing as m:
            waiting += 1
            need = items[m.kind].get(m.id)
            if need and need["gone"] and need["data"]:   # deleted by one while another made something from it
                items[m.kind][m.id] = _with(need, store, gone="")
        except (_Later, OSError):
            waiting += 1
    return waiting


def _days(at: str) -> float:
    try:
        return (datetime.datetime.now(cc.IST) - datetime.datetime.fromisoformat(at)).total_seconds() / 86400
    except (TypeError, ValueError):
        return 0


def _clean(store: Store, seen: dict) -> None:
    """Once a day: what was deleted more than 30 days ago is let go, and this computer's copies nobody has needed for 30 days."""
    if seen["cleaned"] and _days(seen["cleaned"]) < 1:
        return
    for records in seen["items"].values():
        for r in records.values():
            if r["gone"] and _days(r["gone"]) > KEEP_DAYS:
                r.update(data={}, files={})
    used = {name for records in [*seen["items"].values(), *(r for rs in _theirs(store).values() for r in rs)] for r in records.values() for name in r["files"].values()}
    now = cc.now()
    here = {f.name: f for f in (store.mine / "files").rglob("*.*")} if (store.mine / "files").is_dir() else {}
    seen["unused"] = {name: seen["unused"].get(name, now) for name in here if name not in used}
    for name, since in list(seen["unused"].items()):
        if _days(since) > KEEP_DAYS:
            here[name].unlink(missing_ok=True)
            del seen["unused"][name]
    seen["hashes"] = {p: x for p, x in seen["hashes"].items() if Path(p).is_file()}
    seen["cleaned"] = now
    _write(_data() / "shared-seen.json", seen)


# ------------------------------------------------------------------ always on

def _loop() -> None:
    while True:
        safely()
        time.sleep(EVERY)


def safely(**kw) -> None:
    try:
        look(**kw)
        _now["problem"] = ""
    except SharingProblem as e:
        _now["problem"] = str(e)
    except Exception as e:  # noqa: BLE001 - the work on this computer goes on, and so does the next look
        _now["problem"] = "Sharing didn't work just now. It tries again by itself."
        with contextlib.suppress(OSError), (_data() / "shared-errors.log").open("a", encoding="utf-8") as f:
            f.write(f"\n{cc.now()} {type(e).__name__}\n{traceback.format_exc()}")


def start() -> None:
    global _started
    if on() and not _started:
        _started = True
        threading.Thread(target=_loop, daemon=True).start()


# ------------------------------------------------------------------ the page

def _places() -> list[Path]:
    env = os.environ.get("PB_SHARED_LOOK")
    if env is not None:
        return [Path(x) for x in env.split(os.pathsep) if x]
    out = [Path.home() / "My Drive", Path.home() / "Google Drive" / "My Drive"]
    if os.name == "nt":
        for letter in string.ascii_uppercase[3:]:
            top = Path(f"{letter}:\\")
            if not (top / ".shortcut-targets-by-id").exists() and not (top / "My Drive").exists():
                continue
            out.append(top / "My Drive")
            for d in (top / ".shortcut-targets-by-id", top / "Shared drives"):
                with contextlib.suppress(OSError):
                    out += [x for x in d.iterdir() if x.is_dir()]
    return out


def found() -> list[str]:
    """Where the shared folder is on this computer: in My Drive for its owner, behind a shortcut for the others."""
    out = []
    for p in _places():
        with contextlib.suppress(OSError):
            if (p / NAME).is_dir():
                out.append(str((p / NAME).resolve()))
    return list(dict.fromkeys(out))


def connect(folder: str, name: str) -> dict:
    name = " ".join((name or "").split())[:40]
    p = Path((folder or "").strip().strip('"'))
    if not name:
        raise SharingProblem("Type your name, so the others see who made what.")
    if not (folder or "").strip() or not p.is_absolute() or not p.is_dir():
        raise SharingProblem("That folder isn't on this computer. Open Google Drive on it first and sign in with your office account.")
    ours = [config.ROOT.resolve(), config.library().resolve()]
    if any(p.resolve() == x or x in p.resolve().parents or p.resolve() in x.parents for x in ours):
        raise SharingProblem("Choose the folder in Google Drive, not one of Podcast Brain's own.")
    if not (p / "computers").is_dir() and any(not x.name.startswith(".") and x.name.lower() != "desktop.ini" for x in p.iterdir()):
        raise SharingProblem("There are other things in that folder. Sharing needs one of its own.")
    (p / "computers").mkdir(exist_ok=True)
    with _files:
        con = connection()
        same = con.get("folder") == str(p)
        _write(_data() / "shared.json", {"id": con.get("id") or uuid.uuid4().hex[:12], "name": name, "folder": str(p), "on": True})
        if not same:
            _write(_data() / "shared-seen.json", {})
    _now.update(seen=None, problem="")
    start()
    return status()


def disconnect() -> dict:
    """Everything stays on this computer and in the shared folder; they only stop following each other."""
    with _files:
        con = connection()
        if con:
            _write(_data() / "shared.json", {**con, "on": False})
    return status()


BACK = {"carousels": "Carousel", "compilations": "Compilation", "sources": "Video"}


def deleted(items: dict) -> list[dict]:
    out = [{"kind": k, "id": xid, "what": BACK[k], "title": r["data"].get("title") or "Without a name", "guest": r["data"].get("guest") or (items["sources"].get(r["data"].get("source")) or {}).get("data", {}).get("guest") or "",
            "at": r["gone"]} for k in BACK for xid, r in (items.get(k) or {}).items() if r["gone"] and r["data"] and _days(r["gone"]) <= KEEP_DAYS and not r["data"].get("hidden")]
    return sorted(out, key=lambda x: x["at"], reverse=True)


def bring_back(kind: str, xid: str) -> dict:
    """Something deleted, back on everybody's page, with what it was made from."""
    with _round:
        con, seen = connection(), _seen()
        r = (seen["items"].get(kind) or {}).get(xid) if kind in BACK else None
        if not con.get("on") or not r or not r["gone"] or not r["data"]:
            raise SharingProblem("That can't be brought back any more.")
        store = Store(con, seen)

        def back(k: str, i: str) -> None:
            x = seen["items"][k].get(i)
            if not x or not x["gone"]:
                return
            if not x["data"]:
                raise SharingProblem("What it was made from is gone for good, so it can't be brought back.")
            for need in KINDS[k].needs({}, x["data"]):
                back(*need)
            new = _with(x, store, gone="")
            try:
                _take(KINDS[k], i, new, store, None)
            except (_Later, OSError):
                raise SharingProblem("Google Drive is still bringing its pictures. Try again in a minute.")
            seen["items"][k][i] = new
        try:
            back(kind, xid)
        finally:
            _write(_data() / "shared-seen.json", seen)
        for k in BACK:
            _write(store.mine / f"records-{k}.json", {"format": FORMAT, "records": seen["items"].get(k) or {}})
        _now["seen"] = None
    return status()


def thumbnails(items: dict, own: str) -> list[dict]:
    out = [{"id": xid, "file": f"From the team/{xid}.jpg", **{q: r["data"].get(q) or "" for q in ("name", "guest", "at", "made_by")}} for xid, r in (items.get("thumbnails") or {}).items()
           if not r["gone"] and r["data"].get("by") != own and (_team_dir() / f"{xid}.jpg").is_file()]
    return sorted(out, key=lambda x: x["at"], reverse=True)


def status() -> dict:
    from . import actions
    con = connection()
    if not con.get("on"):
        return {"on": False, "found": found(), "name": con.get("name") or actions.EDITOR.split()[0], "folder": con.get("folder") or "", "folder_name": NAME}
    items, people = _seen()["items"], []
    with contextlib.suppress(OSError):
        people = [x["name"] for d in Path(con["folder"], "computers").iterdir() if d.name != con["id"] and (x := _read(d / "computer.json", None)) and isinstance(x.get("name"), str)]
    return {"on": True, "name": con["name"], "folder": con["folder"], "people": sorted(people), "at": _now["at"], "waiting": _now["waiting"], "problem": _now["problem"],
            "deleted": deleted(items), "thumbnails": thumbnails(items, con["id"])}

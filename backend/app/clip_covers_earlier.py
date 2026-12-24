"""The thumbnails worked on before. Shashank, 2026-12-24: "There should be a section where the thumbnails I have worked on
previously can be loaded back into the dock in order to make changes if required and I should be able to name them". Until then
covers that left the page, with their clip or for new ones, were gone: only the finished pictures stayed.

What is kept: every cover that is downloaded, taken off the page with its clip, or replaced by new covers. It is kept as the
design it is (words, photos, pictures, template) with a picture of it, once for each look. Loading one back puts a copy on the
page in a card of its own; the kept one never changes, and a changed copy is kept as another one.
"""
from __future__ import annotations

import copy
import hashlib
import json
import shutil
from pathlib import Path

from . import clip_covers as cc
from . import clip_covers_story as story
from . import clip_covers_templates as templates

MAX_NAME = 60
PICTURES = {"picture": ("youtube", "youtube_draft", ""), "reel": ("instagram", "draft", "-reel")}       # what the page shows of a kept cover
DRAWN = ("draft", "youtube_draft", "checks", "saved")                                                  # made again when it is drawn again
OF_THE_CLIP = ("sha", "name", "file", "transcript", "guest", "stills", "added_at", "credited")


def _path() -> Path:
    return cc.root() / "earlier.json"


def load() -> dict:
    """{"kept": the covers, the newest first; "clips": what a cover's clip is, by the clip's fingerprint; "next": the next id}"""
    d = json.loads(_path().read_text(encoding="utf-8")) if _path().exists() else {}
    return {"kept": d.get("kept") or [], "clips": d.get("clips") or {}, "next": d.get("next") or 1}


def save(d: dict) -> None:
    tmp = _path().with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(_path())


def version() -> str:
    """Another one each time the list changes, so the page knows when to read it again."""
    return str(_path().stat().st_mtime_ns) if _path().exists() else ""


def look_of(c: dict, o: dict) -> str:
    """The same for two covers of a clip that look the same. A cover's number, its name and what can't be seen don't count."""
    formats = cc.formats_of(c)
    template = templates.of(o) if "youtube" in formats else ""
    alone = formats == ("youtube",) and template == "quote"
    seen = [c["sha"], sorted(formats), o.get("hook"), o.get("accent"), o.get("guest_photo"), None if alone else o.get("host_photo"),
            [p["file"] for p in cc._pictures_used(c, o)]]
    if template:
        seen += [template, [(o.get(side) or {}).get("file") for side in templates.PICTURES[template]], templates.words_on(o)[2]]
    if template == "prints":
        seen += [bool(o.get("arrow")), o.get("colours"), o.get("box")]
    if "instagram" in formats:
        seen += [o.get("layout"), cc.pillar_of(c)]
    return hashlib.sha1(json.dumps(seen).encode()).hexdigest()[:16]


# ------------------------------------------------------------------ keeping

def keep(cid: str, numbers: list[int] | None = None, *, downloaded: bool = False) -> None:
    """Keep these covers of a clip (all of them when none are named) as they look now. One that looks the same is there only once."""
    with cc._lock:
        c = cc.get(cid)
        opts = [o for o in c.get("options") or [] if numbers is None or o["n"] in numbers]
        if not opts:
            return
        d = load()
        for o in reversed(opts):                      # so that they stand in the clip's own order
            _keep(d, c, o, downloaded)
        known = d["clips"].get(c["sha"]) or {}
        d["clips"][c["sha"]] = {**{f: c.get(f) for f in OF_THE_CLIP}, "credited": {**(known.get("credited") or {}), **(c.get("credited") or {})}}
        save(d)


def _keep(d: dict, c: dict, o: dict, downloaded: bool) -> None:
    drawn = {k: o.get(draft) for k, (fmt, draft, _) in PICTURES.items() if fmt in cc.formats_of(c)}
    if not all(f and (cc.root() / f).is_file() for f in drawn.values()):
        return                                        # it was never finished
    look = look_of(c, o)
    k = next((k for k in d["kept"] if k["look"] == look), None)
    if k is None:
        k = {"id": f"t-{d['next']}", "look": look, "kept_at": cc.now(), "downloaded": False}
        d["next"] += 1
        d["kept"].insert(0, k)
    elif downloaded:
        d["kept"].remove(k)
        d["kept"].insert(0, k)
        k["kept_at"] = cc.now()
    k["downloaded"] = k["downloaded"] or downloaded or cc.is_saved(c, o)
    i, plan, bd = o["n"] - 1, c.get("plan") or {}, c.get("backdrop")
    mine = lambda things: [x if j == i else {} for j, x in enumerate((things or [])[:i + 1])]      # noqa: E731 - this cover's, in its place
    k.update(sha=c["sha"], makes=c.get("makes") or "both", pillar=c.get("pillar"),
             option=copy.deepcopy({f: v for f, v in o.items() if f not in DRAWN}),
             plan={**plan, "options": mine(plan.get("options"))},
             backdrop={**bd, "support": mine(bd.get("support"))} if bd else None)
    folder = cc.root() / "work" / "earlier"
    folder.mkdir(parents=True, exist_ok=True)
    for what, (_, _, end) in PICTURES.items():
        k[what] = None
        if what in drawn:
            k[what] = cc._rel(Path(shutil.copyfile(cc.root() / drawn[what], folder / f"{k['id']}{end}.jpg")))


def pictures_in_use(but: str = "") -> set[str]:
    """The story pictures a kept cover, or a cover on the page, shows or can swap to; the names of their files. but: a clip that is left out."""
    cards = [{"options": [k["option"]], "backdrop": k["backdrop"]} for k in load()["kept"]]
    cards += [c for c in cc.load()["clips"] if c["id"] != but]
    return {Path(x["file"]).name for c in cards for x in
            [o[side] for o in c.get("options") or [] for side in story.PLACES if o.get(side)]
            + [x for sup in (c.get("backdrop") or {}).get("support") or [] for side in story.PLACES for x in sup.get(side) or []]}


# ------------------------------------------------------------------ the list

def _kept(d: dict, kid: str) -> dict:
    k = next((k for k in d["kept"] if k["id"] == kid), None)
    if not k:
        raise cc.CoverProblem("That thumbnail isn't in the list any more.")
    return k


def _on_page(st: dict) -> dict[str, dict]:
    """Where each cover on the page is, by its look."""
    return {look_of(c, o): {"cid": c["id"], "n": o["n"]} for c in reversed(st["clips"]) for o in c.get("options") or []}


def listed() -> list[dict]:
    """The kept covers for the page, the newest first."""
    with cc._lock:
        d, there = load(), _on_page(cc.load())
    out = []
    for k in d["kept"]:
        o, clip = k["option"], d["clips"][k["sha"]]
        tube = "youtube" in cc.formats_of(k)
        out.append({"id": k["id"], "name": o.get("name") or o.get("hook") or "", "named": bool(o.get("name")), "hook": o.get("hook") or "",
                    "clip": clip["name"], "guest": cc.shown_guest(clip), "template": templates.TEMPLATES[templates.of(o)]["label"] if tube else "",
                    "picture": k["picture"], "reel": k["reel"], "downloaded": k["downloaded"], "kept_at": k["kept_at"],
                    "on_page": there.get(k["look"])})
    return out


def forget(kid: str) -> list[dict]:
    """Take one off the list for good. Files saved in Final Covers and covers on the page stay."""
    with cc._lock:
        d = load()
        k = _kept(d, kid)
        d["kept"].remove(k)
        save(d)
    for what in PICTURES:
        if k.get(what):
            (cc.root() / k[what]).unlink(missing_ok=True)
    return listed()


# ------------------------------------------------------------------ names

def _call(o: dict, name: str) -> None:
    """Without a name of its own a cover goes by its headline."""
    if name and name != o.get("hook"):
        o["name"] = name
    else:
        o.pop("name", None)


def _name(kid: str | None, place: tuple[str, int] | None, name: str) -> None:
    """Name a kept cover or one on the page, and every other place that shows the very same cover."""
    name = " ".join((name or "").split())
    if len(name) > MAX_NAME:
        raise cc.CoverProblem(f"Keep the name to {MAX_NAME} letters or fewer.")
    with cc._lock:
        d, st = load(), cc.load()
        c = cc._clip(st, place[0]) if place else None
        o = cc._opt(c, place[1]) if place else None
        look = look_of(c, o) if place else _kept(d, kid)["look"]
        for x in [o] * bool(place) + [k["option"] for k in d["kept"] if k["look"] == look] \
                + [x for c in st["clips"] for x in c.get("options") or [] if look_of(c, x) == look]:
            _call(x, name)
        cc.save(st)
        if any(k["look"] == look for k in d["kept"]):
            save(d)


def rename(kid: str, name: str) -> list[dict]:
    _name(kid, None, name)
    return listed()


def rename_cover(cid: str, n: int, name: str) -> dict:
    """Name a cover on the page. The name goes along when it is kept, and with every version made from it."""
    _name(None, (cid, n), name)
    return cc.get(cid)


def guest_is(sha: str, guest: str) -> None:
    """The editor said who the guest in a clip is: its kept covers show that name too when they are loaded back."""
    with cc._lock:
        d = load()
        if sha in d["clips"]:
            d["clips"][sha]["guest"] = guest
            save(d)


# ------------------------------------------------------------------ loading one back

def load_back(kid: str) -> dict:
    """Put a copy of a kept cover on the page, first of all, to change it. Returns where it is: {"cid", "n"}. A cover that is on the page
    as it is isn't added again."""
    with cc._lock:
        d, st = load(), cc.load()
        k = _kept(d, kid)
        there = _on_page(st).get(k["look"])
        if there:
            return there
        number = cc.next_number(st)
        c = {**copy.deepcopy(d["clips"][k["sha"]]), "id": f"clip-{number}", "number": number, "loaded": kid, "makes": k["makes"],
             "pillar": k["pillar"], "template": templates.of(k["option"]), "plan": copy.deepcopy(k["plan"]), "backdrop": copy.deepcopy(k["backdrop"]),
             "changes": [], "status": "ready", "finished_at": cc.now()}
        o, notes = _as_it_can_be_drawn(st, c, copy.deepcopy(k["option"]))
        c.update(options=[o], message="Change anything you like. The one under Earlier thumbnails stays as it is." + notes)
        st["clips"].insert(0, c)
        cc.save(st)
    cc.draw_option(c["id"], o["n"])
    return {"cid": c["id"], "n": o["n"]}


def _as_it_can_be_drawn(st: dict, c: dict, o: dict) -> tuple[dict, str]:
    """The cover with the files that are still there, and in plain words what had to be replaced."""
    notes = ""
    for who, person in (("guest", c.get("guest")), ("host", cc.host())):
        key = o.get(f"{who}_photo")
        if person and key and (st["photos"].get(key) or {}).get("person") != person:
            o[f"{who}_photo"] = (cc.ordered_photos(person, c["plan"].get("mood") or "serious", st, who, c) or [""])[0]
            notes += f" {person}'s photo isn't on this computer any more, so another one is used."
    for side, what in (("left", "left picture"), ("right", "right picture"), ("full", "picture behind them")):
        there = lambda p: (cc.root() / p["file"]).is_file()                                          # noqa: E731
        if o.get(side) and not there(o[side]):
            o[side] = next((p for p in story._found(c, o["n"], side) if there(p)), None)
            notes += f" The {what} isn't on this computer any more" + (", so the next one that was found is used." if o[side] else ".")
    return o, notes

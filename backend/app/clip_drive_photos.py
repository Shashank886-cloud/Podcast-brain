"""The team's own expression photos from a Google Drive link. Shashank, 2026-12-29: "there should be another section where we can upload another
drive link for the expressions images of guest and himeesh we have taken during the podcast ... That does not mean that the bot does not take
screenshots from the uploaded clips", and "with the drive add a small section where we type in the name of the guest and yes Himeesh's images can be
reused, if possible store the images of guests segregated by name".

One link and one guest's name. Each photo goes into the folder of whoever is on it, People Photos/<Name>: the bot knows the host's face, so everybody
else in a guest's folder is that guest. One it isn't sure about is marked for the team to check. Claude then looks at the expressions, so the
covers can take the face that fits their feeling. Photos already brought in are skipped."""
from __future__ import annotations

import html
import re
import shutil
import threading
import uuid
from pathlib import Path

from PIL import Image, ImageOps

from . import clip_covers as cc
from . import clip_covers_stills as stills
from . import clip_drive, drive

PHOTO_NAME = re.compile(r"\.(jpe?g|png|webp)$", re.I)
RAW_NAME = re.compile(r"\.(heic|heif|cr2|cr3|nef|arw|dng|raf|orf|rw2|tiff?)$", re.I)      # photos this computer can't open
LONGEST = 4096      # px: larger camera files are made this big; a 4K thumbnail never needs more
SMALLEST = 0.06     # a face shorter than this share of the photo isn't what the photo is of
BESIDE = 0.6        # a second face this large beside the first: two people, no portrait
DEEP = 2            # folders in folders that are opened
_state: dict = {"status": "idle", "message": "", "done": 0, "total": 0}
_lock = threading.Lock()
_cancel = threading.Event()


def state() -> dict:
    with _lock:
        s = {k: v for k, v in _state.items() if k != "job"}
    s["cancelling"] = s["status"] == "working" and _cancel.is_set()
    if s["cancelling"]:
        s["message"] = "Cancelling…"
    return s


def _set(**kw) -> None:
    with _lock:
        _state.update(kw)


def list_folder(folder_id: str, inside: str = "", deep: int = DEEP) -> tuple[list[tuple[str, str, str]], int]:
    """Each photo in a shared folder and the folders in it: (file id, name, the folder's name); and how many are of a kind that can't be opened."""
    page = clip_drive.folder_page(folder_id)
    out, raw = [], 0
    for part in re.split(r'(?=id="entry-[A-Za-z0-9_-]{10,}")', page)[1:]:
        fid = re.match(r'id="entry-([A-Za-z0-9_-]{10,})"', part)[1]
        m = re.search(r'flip-entry-title">([^<]*)<', part)
        name = html.unescape(m[1]).strip() if m else ""
        sub = re.search(r"/folders/([A-Za-z0-9_-]{10,})", part)
        if sub:
            if deep > 1:
                more, r = list_folder(sub[1], name, deep - 1)
                out, raw = out + more, raw + r
        elif PHOTO_NAME.search(name):
            out.append((fid, name, inside))
        elif RAW_NAME.search(name):
            raw += 1
    return out, raw


def start(url: str, guest: str, *, background: bool = True) -> dict:
    kind, fid = clip_drive.parse(url)
    if not (guest or "").strip():
        raise cc.CoverProblem("Type the guest's name first, so the photos are kept under it.")
    guest = cc.clean_name(guest)
    if guest.lower().startswith(cc.UNKNOWN.lower()):
        raise cc.CoverProblem("Type the guest's real name.")
    guest = next((x["name"] for x in cc.people() if x["name"].lower() == guest.lower()), guest)
    with _lock:
        if _state["status"] == "working":
            raise cc.CoverProblem("Photos are already coming in from Google Drive. Wait for them to finish.")
        _cancel.clear()
        _state.update(status="working", message="Reading the Google Drive link…", done=0, total=0)
    if background:
        threading.Thread(target=_run, args=(kind, fid, guest), daemon=True).start()
    else:
        _run(kind, fid, guest)
    return cc.status()


def cancel() -> dict:
    """Photos already in stay."""
    with _lock:
        job = _state.get("job") if _state["status"] == "working" else None
        if _state["status"] == "working":
            _cancel.set()
    if job:
        drive.cancel(job)
    return cc.status()


def _fetch(fid: str, name: str) -> tuple[Path, str]:
    job = f"photo-{uuid.uuid4().hex[:10]}"
    with drive._jobs_lock:
        drive._jobs[job] = {"job_id": job, "episode_id": "clip-covers", "kind": "PHOTO", "link": "", "file_id": fid, "status": "downloading", "bytes": 0,
                            "total": None, "message": "", "started_at": drive._now(), "result": None, "retries": 0}
    _set(job=job)
    if _cancel.is_set():
        drive.cancel(job)
    try:
        part, got = drive._download(job, fid)
    except drive.ImportProblem as e:
        raise cc.CoverProblem(str(e))
    finally:
        _set(job=None)
        with drive._jobs_lock:
            drive._jobs.pop(job, None)
    return part, name or got


def _run(kind: str, fid: str, guest: str) -> None:
    count = {cc.host(): 0, guest: 0}
    left: dict[str, int] = {}
    unsure = 0
    try:
        files, raw = list_folder(fid) if kind == "folder" else ([(fid, "", "")], 0)
        if raw:
            left["in a format that can't be opened here (save them as JPG)"] = raw
        if not files:
            raise cc.CoverProblem("There are no photos in that folder." if not raw else "The photos in that folder are in a format that can't be opened here. Save them as JPG.")
        with cc._lock:
            got = set(cc.load()["settings"].get("drive_photo_ids") or [])
        todo = [x for x in files if x[0] not in got]
        if not todo:
            _set(status="done", message="Nothing new: every photo in that link is already here.")
            return
        _set(total=len(todo))
        look = _Look(guest)
        for k, (file_id, name, inside) in enumerate(todo, 1):
            if _cancel.is_set():
                raise drive.ImportCancelled("Cancelled.")
            _set(done=k - 1, message=f"Bringing in photo {k} of {len(todo)}…")
            part, name = _fetch(file_id, name)
            try:
                who, sure, why = look.at(part, inside)
                if not who:
                    left[why] = left.get(why, 0) + 1
                elif keep(part, name, who, sure):
                    count[who] += 1
                    unsure += not sure
            finally:
                part.unlink(missing_ok=True)
                part.with_suffix(".json").unlink(missing_ok=True)
            with cc._lock:
                st = cc.load()
                st["settings"]["drive_photo_ids"] = sorted(set(st["settings"].get("drive_photo_ids") or []) | {file_id})
                cc.save(st)
            _set(done=k)
        named = _finish(guest) if sum(count.values()) else ""
        _set(status="done", message=_said(count, left, unsure) + named)
    except drive.ImportCancelled:
        _finish(guest, look=False)
        n = sum(count.values())
        _set(status="cancelled", message=f"Cancelled. {n} photo{'' if n == 1 else 's'} that had come in {'is' if n == 1 else 'are'} kept." if n else "Cancelled. No photos were added.")
    except cc.CoverProblem as e:
        _finish(guest, look=False)
        _set(status="failed", message=str(e))
    except Exception as e:  # noqa: BLE001 - say what stopped it
        _set(status="failed", message=cc._plain_error(e))


class _Look:
    """Who is on a photo."""

    def __init__(self, guest: str):
        self.guest, self.eyes = guest, stills._Eyes() if stills.works() else None
        known = stills._memory() if self.eyes else {}
        self.host, self.theirs = known.get(cc.host()), known.get(guest)

    def at(self, file: Path, inside: str = "") -> tuple[str, bool, str]:
        """(whose photo it is or "", whether that is sure, why it was left out)."""
        try:
            with Image.open(file) as im:
                im = ImageOps.exif_transpose(im).convert("RGB")
        except Exception:  # noqa: BLE001 - whatever is wrong with it, it isn't a photo
            return "", False, "that couldn't be opened"
        folder = self._folder(inside)
        if self.guest == cc.host():
            return (cc.host(), True, "") if cc.face_box(im) else ("", False, "without a clear face")
        if not self.eyes:
            return (folder or self.guest, bool(folder), "") if cc.face_box(im) else ("", False, "without a clear face")
        faces = [f for f in self.eyes.faces(im) if f["fh"] >= SMALLEST]
        if not faces:
            return "", False, "without a clear face"
        if len(faces) > 1 and faces[1]["fh"] >= BESIDE * faces[0]["fh"]:
            return "", False, "with two people in them"
        if self.host is None:                            # nobody has shown the bot the host's face yet
            return folder or self.guest, bool(folder), ""
        like = stills._like(faces[:1], self.host)
        them = stills._like(faces[:1], self.theirs) if self.theirs is not None else 0.0
        if like >= stills.SAME and like > them:
            return cc.host(), True, ""
        if like < stills.OTHER or them >= stills.SAME:
            return self.guest, True, ""
        return (folder, True, "") if folder else (cc.host() if like > max(them, 0.45) else self.guest, False, "")

    def _folder(self, inside: str) -> str:
        """The person a folder in the link is named after."""
        name = set(cc.plain(inside).split())
        for who in (cc.host(), self.guest):
            if name & {w for w in cc.plain(who).split() if len(w) > 2}:
                return who
        return ""


def keep(file: Path, name: str, who: str, sure: bool = True) -> bool:
    """One photo into that person's folder, no larger than a 4K cover needs. False when it is there already."""
    folder = cc.photos_dir() / who
    folder.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r"[^\w\- ]+", "", Path(name).stem).strip()[:60] or "photo"
    tmp = folder / f".{uuid.uuid4().hex}.jpg"
    try:
        with Image.open(file) as im:
            kind = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}.get(im.format or "")
            if kind and max(im.size) <= LONGEST:
                shutil.copyfile(file, tmp)
            else:
                kind, im = ".jpg", ImageOps.exif_transpose(im).convert("RGB")
                im.thumbnail((LONGEST, LONGEST), Image.LANCZOS)
                im.save(tmp, quality=95)
        key = cc._fingerprint(tmp)
        with cc._lock:
            photos = cc.scan_photos()
            if key in photos and not photos[key].get("still"):
                return False
            dest, k = folder / f"{stem}{kind}", 2
            while dest.exists():
                dest, k = folder / f"{stem} {k}{kind}", k + 1
            tmp.replace(dest)
            cc.scan_photos()
            st = cc.load()
            rec = st["photos"][key]
            rec["from_drive"] = True
            if not sure:
                rec["unsure"] = True
            cc.save(st)
        return True
    finally:
        tmp.unlink(missing_ok=True)


def _finish(guest: str, look: bool = True) -> str:
    """Remember the faces, look at the expressions, and give a clip whose guest had no name yet this one when it is the same face."""
    try:
        if stills.works():
            stills._learn_from_photos(stills._Eyes())
        if not look:
            return ""
        _set(message="Claude is looking at the expressions…")
        work = cc.root() / "work" / "drive photos"
        work.mkdir(parents=True, exist_ok=True)
        cc.tag_photos(work)
    except Exception as e:  # noqa: BLE001 - the photos are in; they are looked at again with the next clip
        cc._plain_error(e)
        return " Claude couldn't look at the expressions yet. That happens with the next clip."
    return _name_clips(guest)


def _name_clips(guest: str) -> str:
    known = stills._memory() if stills.works() else {}
    if guest == cc.host() or guest not in known:
        return ""
    done = []
    for name in {c.get("guest") or "" for c in cc.load()["clips"]}:
        if not name.startswith(cc.UNKNOWN) or name not in known:
            continue
        if stills._like([{"sig": s} for s in known[name]], known[guest]) < stills.SAME:
            continue
        for c in cc.load()["clips"]:
            if c.get("guest") == name:
                try:
                    cc.set_guest(c["id"], guest)
                    done.append(c["name"])
                except cc.CoverProblem:                  # Claude is working on it: the name can be typed under Guest
                    pass
    done = list(dict.fromkeys(done))
    return f" The guest in {cc._and(done)} is the same person, so {'it has' if len(done) == 1 else 'they have'} that name now." if done else ""


def _said(count: dict, left: dict, unsure: int) -> str:
    came = [f"{n} of {who}" for who, n in count.items() if n]
    out = f"Added {cc._and(came)}." if came else "No new photos were added."
    if unsure:
        out += f" {unsure} {'needs' if unsure == 1 else 'need'} a check: I wasn't sure who it is."
    if left:
        out += " Left out: " + ", ".join(f"{n} {why}" for why, n in left.items()) + "."
    return out


# ------------------------------------------------------------------ putting a photo right

def _free(st: dict, key: str) -> dict:
    """The photo, unless a cover shows it."""
    v = st["photos"].get(key)
    if not v:
        raise cc.CoverProblem("That photo isn't there any more.")
    for c in st["clips"]:
        for o in c.get("options") or []:
            if key in (o.get("host_photo"), o.get("guest_photo")):
                raise cc.CoverProblem(f"Cover {o['n']} of {c['name']} shows this photo. Choose another one there first.")
        if any(key in (m.get("host_photo"), m.get("guest_photo")) for m in c.get("mockups") or []):
            raise cc.CoverProblem(f"A mockup of {c['name']} shows this photo. Make its final thumbnails or new mockups first.")
    return v


def _move(src: Path, folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    dest, k = folder / src.name, 2
    while dest.exists():
        dest, k = folder / f"{src.stem} {k}{src.suffix}", k + 1
    src.replace(dest)


def belongs_to(key: str, person: str) -> dict:
    """The team says who is on a photo."""
    person = cc.clean_name(person)
    with cc._lock:
        cc.scan_photos()
        st = cc.load()
        v = st["photos"].get(key) or {}
        if v.get("person") != person:
            v = _free(st, key)
            if v.get("still"):
                raise cc.CoverProblem("That one was taken from a clip. Only photos you gave can be moved.")
            _move(cc.root() / v["file"], cc.photos_dir() / person)
            cc.scan_photos()
            st = cc.load()
        st["photos"][key].pop("unsure", None)
        cc.save(st)
    return cc.status()


def away(v: dict) -> None:
    _move(cc.root() / v["file"], cc.root() / "Removed Photos" / v["person"])


def remove(key: str) -> dict:
    """Off the covers and off the page. The file is kept in Clip Covers/Removed Photos."""
    from . import shared
    with cc._lock:
        cc.scan_photos()
        v = _free(cc.load(), key)
        away(v)
        cc.scan_photos()
        shared.gone("photos", key)
    return cc.status()

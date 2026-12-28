"""Stills of Himeesh and the guest, taken from the clip itself, so nobody has to add photos first.

Shashank, 2026-12-22: "can't it take screenshots from the uploaded clips?" and, with a sheet of 30 stills, "this is himeesh,
make sure the bot remembers his face".

1. _look: go through the clip (its key frames: the best ones, and quick to read) and find every face, with a signature of 128
   numbers each. Both models come with the code and run on this computer.
2. _groups: put the faces of one person together. Posters, faces in the b-roll and blurred heads in the foreground end up in
   small or soft groups and are left out.
3. _who: the group that looks like the host's remembered face is the host. The largest other one is the guest, recognised too
   if they were in an earlier clip. A face it isn't sure about is used for nobody.
4. _in_the_talk and _best: about a dozen of each: dressed as in the conversation (not from a promo at the end), large, sharp,
   the whole head in the picture, and different from each other.
5. They are saved full size in People Photos/<Name>/From clips and tagged by Claude like any photo (it drops blinks).

Faces are remembered in Clip Covers/Faces/<Name>.json, on this computer only: numbers, not pictures, and never in the code,
which is public. Every photo someone files under a name teaches the bot that face too. To forget a face, delete its file."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from PIL import Image, ImageOps

from . import clip_covers as cc

SIGN_MODEL = Path(__file__).parent / "models" / "face_recognition_sface_2021dec.onnx"   # OpenCV's SFace, Apache 2.0
WANT = 12          # stills of one person from one clip
ENOUGH = 12        # with this many good photos of their own, nobody needs stills
LOOKS = 240        # frames looked at in one clip
FEW = 40           # with fewer key frames than this, ordinary frames are looked at instead
SIDE = 960         # px: the frames are looked at this small; the stills are saved full size
# How alike two signatures are (1 is the same). Himeesh in three episodes, with other glasses, clothes and light: 0.57 and
# up. Everyone else: under 0.4. In between it isn't sure.
SAME, OTHER = 0.5, 0.4
ELSEWHERE = 0.33   # and in a photo from another day that names them: other make-up, light and age
DRESSED = 0.68     # how alike the clothes are: 0.84 and up in one conversation, whatever the camera
MIN_PX = 150       # a face shorter than this at full size is too soft for a cover
KEEP = 80          # signatures of one person that someone confirmed, at most
CLIPS = 8          # and the ones the bot found itself, from this many clips
MOMENT = 4         # stills of one person from the moment one cover is about
LONGEST = 18       # seconds: no more of one moment is looked through
CLOSE = 28         # looks from one moment that are studied closely, at most


class AskWho(Exception):
    """Nobody has told the bot yet what the host looks like: the page asks once. faces: the people found, largest first."""

    def __init__(self, faces: list[dict]):
        super().__init__("who is the host?")
        self.faces = faces


def works() -> bool:
    try:
        import cv2  # noqa: PLC0415
    except ImportError:
        return False
    return SIGN_MODEL.exists() and cc.FACE_MODEL.exists() and hasattr(cv2, "FaceRecognizerSF")


# ------------------------------------------------------------------ faces in a picture

class _Eyes:
    """The two models: one finds faces, one gives each its signature."""

    def __init__(self):
        import cv2  # noqa: PLC0415
        self.cv2 = cv2
        self.find = cv2.FaceDetectorYN.create(str(cc.FACE_MODEL), "", (320, 320), 0.75, 0.3, 50)
        self.sign = cv2.FaceRecognizerSF.create(str(SIGN_MODEL), "")

    def faces(self, im: Image.Image) -> list[dict]:
        """Every face, largest first: its signature, height (forehead to chin, as cc.face_box measures it) as a share of the
        picture, which way it is turned, how sharp it is, whether the picture cuts the head off, and what its expression is
        made of (look), to tell two stills apart."""
        import numpy as np  # noqa: PLC0415
        im = im.convert("RGB")
        im.thumbnail((SIDE, SIDE))
        a = np.asarray(im)[:, :, ::-1].copy()
        h, w = a.shape[:2]
        self.find.setInputSize((w, h))
        _, rows = self.find.detect(a)
        out = []
        for r in (rows if rows is not None else []):
            eyes, nose, mouth = ((r[4] + r[6]) / 2, (r[5] + r[7]) / 2), (r[8], r[9]), ((r[10] + r[12]) / 2, (r[11] + r[13]) / 2)
            d = max(1.0, float(np.hypot(mouth[0] - eyes[0], mouth[1] - eyes[1])))
            apart = max(1.0, float(np.hypot(r[6] - r[4], r[7] - r[5])))
            crop = self.sign.alignCrop(a, r)
            grey = self.cv2.cvtColor(crop, self.cv2.COLOR_BGR2GRAY)
            small = self.cv2.resize(grey[24:104, 16:96], (10, 10), interpolation=self.cv2.INTER_AREA).astype(np.float32).flatten()
            small = (small - small.mean()) / (small.std() + 1e-6) / 10
            turn = float((nose[0] - eyes[0]) / apart)
            out.append({"sig": _unit(self.sign.feature(crop).flatten()), "fh": 2.8 * d / h, "turn": turn,
                        "wear": self._wear(a, (eyes[0] + mouth[0]) / 2, eyes[1] + 1.8 * d, 2.8 * d),
                        "sharp": float(self.cv2.Laplacian(grey, self.cv2.CV_64F).var()),
                        "cut": bool(eyes[1] - 2.26 * d < 0 or r[0] < 0 or r[0] + r[2] > w or r[1] + r[3] > h),
                        "box": [float(v) for v in (r[0] / w, r[1] / h, r[2] / w, r[3] / h)],
                        "look": np.concatenate([[turn, float((r[12] - r[10]) / apart), float((mouth[1] - nose[1]) / d)], small])})
        return sorted(out, key=lambda f: -f["fh"])


    def _wear(self, a, x: float, chin: float, tall: float):
        """The colours of the clothes: what is under the chin, about two faces wide and one high."""
        h, w = a.shape[:2]
        part = a[int(min(h - 2, chin + 0.25 * tall)):int(min(h, chin + 1.25 * tall)), int(max(0, x - 0.9 * tall)):int(min(w, x + 0.9 * tall))]
        if part.shape[0] < 8 or part.shape[1] < 8:
            return None
        lab = self.cv2.cvtColor(part, self.cv2.COLOR_BGR2LAB)
        hist = self.cv2.GaussianBlur(self.cv2.calcHist([lab], [0, 1, 2], None, [8, 16, 16], [0, 256, 64, 192, 64, 192]).reshape(8, 256), (3, 3), 0)
        return _unit(hist.flatten() ** 0.5)


    def turned(self, im: Image.Image) -> bool:
        """A quick look: is somebody large in the picture, turned to one side?"""
        import numpy as np  # noqa: PLC0415
        im = im.convert("RGB")
        im.thumbnail((480, 480))
        a = np.asarray(im)[:, :, ::-1].copy()
        self.find.setInputSize((a.shape[1], a.shape[0]))
        _, rows = self.find.detect(a)
        return any(r[3] >= 0.22 * a.shape[0] and abs(cc.head_turn(r)) >= 0.8 * cc.TURNED for r in (rows if rows is not None else []))


def _unit(v):
    import numpy as np  # noqa: PLC0415
    v = np.asarray(v, dtype=np.float32)
    return v / (float(np.linalg.norm(v)) or 1.0)


# ------------------------------------------------------------------ remembering people

def _file(name: str) -> Path:
    d = cc.root() / "Faces"
    d.mkdir(exist_ok=True)
    return d / f"{name}.json"


def _known(name: str) -> dict:
    try:
        return json.loads(_file(name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"name": name, "confirmed": [], "seen": {}, "photos": []}


def _write(name: str, k: dict) -> None:
    k["updated_at"] = cc.now()
    tmp = _file(name).with_suffix(".tmp")
    tmp.write_text(json.dumps(k), encoding="utf-8")
    tmp.replace(_file(name))


def _all(k: dict) -> list:
    return k["confirmed"] + [s for sigs in k["seen"].values() for s in sigs]


def remember(name: str, sigs: list, clip: str = "", photos: list | None = None) -> None:
    """Add these signatures of a person, unless they look just like one it has. With clip, they are the bot's own finds in that
    clip; without, someone said who it is (a click, a typed name, or a photo filed under the name) and they are kept for good."""
    import numpy as np  # noqa: PLC0415
    k = _known(name)
    have, new = [np.asarray(x, dtype=np.float32) for x in _all(k)], []
    for s in sigs:
        s = np.asarray(s, dtype=np.float32)
        if all(float(s @ x) < 0.92 for x in have):
            have.append(s)
            new.append([round(float(v), 4) for v in s])
    if clip:
        k["seen"] = dict(list({**k["seen"], clip: new}.items())[-CLIPS:])
    else:
        k["confirmed"] = (k["confirmed"] + new)[-KEEP:]
    k["photos"] = sorted(set(k.get("photos") or []) | set(photos or []))
    _write(name, k)


def _learn_from_photos(eyes: _Eyes) -> None:
    """Every photo someone filed under a name shows that person: learn it once. Stills the bot took don't count here."""
    by: dict[str, list] = {}
    for key, v in cc.scan_photos().items():
        if not v.get("still") and v.get("usable", True):
            by.setdefault(v["person"], []).append((key, v["file"]))
    for name, photos in by.items():
        had = set(_known(name).get("photos") or [])
        new = [(k, f) for k, f in photos if k not in had][:40]
        sigs = []
        for _, f in new:
            try:
                found = eyes.faces(ImageOps.exif_transpose(Image.open(cc.root() / f)))
            except OSError:
                continue
            if found:
                sigs.append(found[0]["sig"])
        if new:
            remember(name, sigs, photos=[k for k, _ in new])


def _memory() -> dict:
    """{name: their signatures}, for everyone it remembers."""
    import numpy as np  # noqa: PLC0415
    out = {}
    for f in sorted((cc.root() / "Faces").glob("*.json")) if (cc.root() / "Faces").is_dir() else []:
        sigs = _all(_known(f.stem))
        if sigs:
            out[f.stem] = np.asarray(sigs, dtype=np.float32)
    return out


def _like(faces: list[dict], known) -> float:
    """How much these faces look like a remembered person: for each, its five best matches, then the average."""
    import numpy as np  # noqa: PLC0415
    s = np.sort(np.stack([f["sig"] for f in faces]) @ known.T, axis=1)[:, -5:]
    return float(s.mean())


def shows(name: str):
    """A check for photos found of someone whose face the bot remembers: does this one show them? None for anyone else: their name
    in the photo's title has to do."""
    known = _memory().get(name)
    if known is None or not works():
        return None
    eyes = _Eyes()

    def check(file: Path) -> bool:
        try:
            with Image.open(file) as im:
                return any(_like([f], known) >= ELSEWHERE for f in eyes.faces(ImageOps.exif_transpose(im)))
        except OSError:
            return False
    return check


# ------------------------------------------------------------------ the people in a clip

def _frames(video: Path, d: Path) -> list[tuple[float, Path]]:
    """(time, small picture) through the clip. Key frames are stored best and can be read without the rest of the video."""
    d.mkdir(parents=True, exist_ok=True)
    length = cc.seconds_of(video)
    if not length:
        raise cc.CoverProblem("The clip's video can't be read.")
    got = _pull(video, d, length / LOOKS, True)
    return got if len(got) >= FEW else _pull(video, d, max(0.4, length / LOOKS), False)


def _pull(video: Path, d: Path, gap: float, key_frames: bool, start: float = 0.0, length: float | None = None) -> list[tuple[float, Path]]:
    vf = (f"select='isnan(prev_selected_t)+gte(t-prev_selected_t,{gap:.3f})',showinfo,"
          f"scale=w='if(gte(iw,ih),min({SIDE},iw),-2)':h='if(gte(iw,ih),-2,min({SIDE},ih))'")
    for once in (("-fps_mode", "passthrough"), ("-vsync", "0")):       # each frame once: said the new way, then for ffmpeg before 5.1
        for old in d.glob("f*.jpg"):
            old.unlink()
        p = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-y", *(["-skip_frame", "nokey"] if key_frames else []),
                            *(["-ss", f"{start:.3f}", "-t", f"{length:.3f}"] if length else []), "-i", str(video),
                            "-an", "-vf", vf, *once, "-q:v", "3", str(d / "f%05d.jpg")], capture_output=True, text=True, errors="replace")
        files = sorted(d.glob("f*.jpg"))
        if files:
            break
    times = [float(x) + (start if length else 0) for x in re.findall(r"\bpts_time:\s*([\d.]+)", p.stderr)]
    return list(zip(times, files))


def _look(video: Path, d: Path, eyes: _Eyes) -> list[dict]:
    """Every face in the clip that is large and sharp enough to tell who it is."""
    out = []
    for t, f in _frames(video, d):
        with Image.open(f) as im:
            size, found = im.size, eyes.faces(im)
        for x in found:
            others = [y["fh"] for y in found if y is not x]
            x.update(t=t, alone=not others or max(others) < 0.45 * x["fh"], wide=size[0] >= size[1])
        out += [x for x in found if x["fh"] >= 0.1]
    if not out:
        return []
    top = sorted(x["sharp"] for x in out)[-max(1, len(out) // 4)]      # what sharp means in this clip
    return [x for x in out if x["sharp"] >= 0.2 * top]


def _groups(faces: list[dict]) -> list[dict]:
    """The faces put together by person, the one seen largest and longest first."""
    out: list[dict] = []
    for f in sorted(faces, key=lambda f: -f["sharp"] * f["fh"]):
        best = max(out, key=lambda g: float(g["mid"] @ f["sig"]), default=None)
        if best is not None and float(best["mid"] @ f["sig"]) >= SAME:
            best["faces"].append(f)
            best["mid"] = _unit(sum(x["sig"] for x in best["faces"]))
        else:
            out.append({"mid": f["sig"], "faces": [f]})
    i = 0
    while i < len(out):                              # someone from the front and from the side can start as two
        j = next((j for j in range(i + 1, len(out)) if float(out[i]["mid"] @ out[j]["mid"]) >= SAME + 0.05), None)
        if j is None:
            i += 1
            continue
        out[i]["faces"] += out.pop(j)["faces"]
        out[i]["mid"] = _unit(sum(x["sig"] for x in out[i]["faces"]))
    return sorted(out, key=lambda g: -sum(f["fh"] for f in g["faces"]))


def _who(groups: list[dict], absent: bool = False) -> tuple[list[dict], list[dict], str]:
    """(the host's faces, the guest's faces, the guest's name if the bot knows them). absent: the editor said the host isn't in
    this clip."""
    known = _memory()
    host = known.pop(cc.host(), None)
    people = [g for g in groups if len(g["faces"]) >= 3]
    if host is None and people and not absent:
        raise AskWho([_portrait(g) for g in people[:3]])
    score = [0.0 if host is None else _like(g["faces"], host) for g in groups]
    mine = [f for g, s in zip(groups, score) if s >= SAME for f in g["faces"] if _like([f], host) >= SAME]
    rest = [g for g, s in zip(groups, score) if s < OTHER and len(g["faces"]) >= 3]
    if not rest:
        return mine, [], ""
    guest = rest[0]
    names = {n: _like(guest["faces"], k) for n, k in known.items()}
    best = max(names, key=names.get, default="")
    theirs = [f for f in guest["faces"] if float(f["sig"] @ guest["mid"]) >= SAME and (host is None or _like([f], host) < OTHER)]
    return mine, theirs, best if best and names[best] >= SAME else ""


def _portrait(g: dict) -> dict:
    f = max(g["faces"], key=lambda f: (not f["cut"], f["alone"], f["sharp"] * f["fh"]))
    return {"t": f["t"], "box": f["box"], "sigs": [[round(float(v), 4) for v in x["sig"]] for x in g["faces"][:KEEP]]}


def _in_the_talk(faces: list[dict], other: list[dict]) -> list[dict]:
    """Only the ones from the conversation. The host often has a promo at the end too, in other clothes and another room: that
    is after the guest was last seen (other: the guest's faces). One cut into the middle shows by the clothes."""
    import numpy as np  # noqa: PLC0415
    talk = [f for f in faces if f["wear"] is not None and (not other or other[0]["t"] - 3 <= f["t"] <= other[-1]["t"] + 3)]
    if len(talk) < 3:
        return talk
    all_of = np.stack([f["wear"] for f in talk])
    usual = all_of[int((all_of @ all_of.T).sum(axis=1).argmax())]
    return [f for f in talk if float(f["wear"] @ usual) >= DRESSED]


def _best(faces: list[dict], height: int, n: int = WANT, apart: float = 1.5) -> list[dict]:
    """The stills to keep: the whole head, alone in the shot, large and sharp, and as different from each other as they come
    (talking, listening, laughing, a hand on the chin), so three covers can show three different moments."""
    import numpy as np  # noqa: PLC0415
    largest = max((f["fh"] for f in faces), default=0)
    big = [f for f in faces if f["fh"] * height >= MIN_PX] or [f for f in faces if f["fh"] >= 0.8 * largest]   # a small picture
    good = [f for f in big if not f["cut"] and f["alone"]] or [f for f in big if not f["cut"]]
    if not good:
        return []
    mid = float(np.median([f["sharp"] for f in good]))
    good = [f for f in good if f["sharp"] >= 0.6 * mid]                  # not the ones caught moving
    worth = [min(1.0, f["fh"] * height / cc.SMALL_FACE) + 0.5 * min(1.5, f["sharp"] / (mid or 1)) for f in good]
    out = [int(np.argmax(worth))]
    while len(out) < n:
        far = [min(float(np.linalg.norm(f["look"] - good[k]["look"])) for k in out) for f in good]
        free = [i for i, f in enumerate(good) if all(abs(f["t"] - good[k]["t"]) >= apart for k in out)]
        if not free:
            break
        out.append(max(free, key=lambda i: worth[i] + 0.8 * far[i]))
    return sorted((good[i] for i in out), key=lambda f: f["t"])


# ------------------------------------------------------------------ taking them

def _photo_count(st: dict, name: str) -> int:
    return sum(1 for v in st["photos"].values() if v.get("person") == name and not v.get("still") and v.get("usable", True))


def take(cid: str, work: Path) -> str:
    """Stills of the host and the guest from this clip, once per clip, for whoever doesn't have enough photos of their own.
    Sets the clip's guest when it can tell. Returns a sentence for the editor when something is missing."""
    c = cc.get(cid)
    if c.get("stills") or not works():
        return ""
    eyes = _Eyes()
    _learn_from_photos(eyes)
    video, d = Path(c["file"]), work / "stills"
    d.mkdir(parents=True, exist_ok=True)
    groups = _groups(_look(video, d, eyes))
    try:
        mine, theirs, known = _who(groups, bool(c.get("host_absent")))
    except AskWho as e:
        for i, f in enumerate(e.faces):
            f["file"] = _show(video, f, d / f"who-{i}.jpg")
        (d / "who.json").write_text(json.dumps([f["sigs"] for f in e.faces]), encoding="utf-8")
        raise
    finally:
        for f in d.glob("f*.jpg"):
            f.unlink()
    guest = c.get("guest") or known or (_name(c, work) if theirs else "")
    if theirs and not guest:
        guest = cc.UNKNOWN + cc.clean_name(c["name"])
    mine, theirs = (sorted(x, key=lambda f: f["t"]) for x in (mine, theirs))
    st, height, took = cc.load(), _height(video), {}
    for name, faces in ((cc.host(), mine), (guest, theirs)):
        talk = _in_the_talk(faces, theirs if name == cc.host() else [])
        picks = _best(talk, height) if talk and _photo_count(st, name) < ENOUGH else []
        if faces and len(picks) < 3 and not any(v["person"] == name and cc.fits_clip(v, {**c, "guest": guest}) for v in st["photos"].values()):
            picks = _best(faces, height)            # a promo still is better than no photo of them at all
        took[name] = _save(video, c, name, guest, picks)
        if faces and (name == cc.host() or known in ("", name)):
            remember(name, [f["sig"] for f in picks or faces[:WANT]], clip=c["sha"])
    cc._update(cid, guest=guest, stills={"at": cc.now(), "host": took.get(cc.host(), 0), "guest": took.get(guest, 0) if guest else 0})
    return "" if mine else f" {cc.host()} wasn't seen clearly in this clip, so earlier photos are used if there are any."


def _between(video: Path, d: Path, a: float, b: float, eyes: _Eyes) -> list[dict]:
    """The faces in one stretch of the clip: three quick looks a second, and a close one where somebody is turned to the side."""
    out, worth = [], []
    try:
        for t, f in _pull(video, d, 0.33, False, a, b - a):
            with Image.open(f) as im:
                if eyes.turned(im):
                    worth.append((t, f))
        for t, f in worth[::max(1, -(-len(worth) // CLOSE))]:
            with Image.open(f) as im:
                found = eyes.faces(im)
            for x in found:
                others = [y["fh"] for y in found if y is not x]
                x.update(t=t, alone=not others or max(others) < 0.45 * x["fh"])
            out += [x for x in found if x["fh"] >= 0.1]
    finally:
        for f in d.glob("f*.jpg"):
            f.unlink()
    return out


def at_moments(cid: str, work: Path, moments: list) -> int:
    """More stills of the host and the guest, from the very moments the covers are about, for whoever has no photos of their own: the
    face that goes with a story is the one they had while telling it. Only faces it is sure about, turned to the other person.
    moments: {"start", "end"} in seconds, or None. Returns how many were taken."""
    c, st = cc.get(cid), cc.load()
    known = _memory() if works() else {}
    people = [n for n in (cc.host(), c.get("guest")) if n and n in known and _photo_count(st, n) < ENOUGH]
    spans: list[list[float]] = []
    for a, b in sorted((max(0.0, m["start"] - 1), min(m["end"], m["start"] + LONGEST) + 3) for m in moments if m):
        if spans and a <= spans[-1][1]:
            spans[-1][1] = max(b, spans[-1][1])
        else:
            spans.append([a, b])
    if not people or not spans:
        return 0
    video, d, eyes = Path(c["file"]), work / "stills", _Eyes()
    d.mkdir(parents=True, exist_ok=True)
    height, took = None, 0
    for a, b in spans:
        faces = _between(video, d, a, b, eyes)
        for name in people:
            mine = [f for f in faces if abs(f["turn"]) >= cc.TURNED and _like([f], known[name]) >= SAME]
            if mine:
                height = height or _height(video)
                took += _save(video, c, name, c.get("guest") or "", _best(mine, height, MOMENT * max(1, round((b - a) / 20)), 0.7))
    return took


def _height(video: Path) -> int:
    """How tall the picture is as it is shown (a phone video can be stored on its side)."""
    p = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(video), "-frames:v", "1", "-vf", "showinfo", "-f", "null", "-"],
                       capture_output=True, text=True, errors="replace")
    m = re.search(r"\bs:(\d+)x(\d+)", p.stderr)
    return int(m.group(2)) if m else 1080


def _grab(video: Path, t: float, dest: Path) -> bool:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{max(0.0, t - 0.004):.3f}", "-i", str(video), "-frames:v", "1", "-q:v", "1", str(dest)],
                   capture_output=True)
    return dest.exists() and dest.stat().st_size > 0


def _save(video: Path, c: dict, name: str, guest: str, picks: list[dict]) -> int:
    if not picks:
        return 0
    folder = cc.photos_dir() / name / cc.STILLS
    folder.mkdir(parents=True, exist_ok=True)
    clip = re.sub(r"[^\w\- ]+", "", c["name"]).strip()[:70] or c["id"]
    keys = {}
    for f in picks:
        dest = folder / f"{clip} at {int(f['t'] // 60)}m{f['t'] % 60:04.1f}s.jpg"
        if _grab(video, f["t"], dest):
            keys[cc._fingerprint(dest)] = {"clip": c["sha"], "name": c["name"], "guest": guest, "t": round(f["t"], 2)}
    with cc._lock:
        cc.scan_photos()
        st = cc.load()
        for k, still in keys.items():
            if k in st["photos"]:
                st["photos"][k]["still"] = still
        cc.save(st)
    return len(keys)


def _show(video: Path, f: dict, dest: Path) -> str:
    """One person's face, for the page's question."""
    if _grab(video, f["t"], dest):
        with Image.open(dest) as im:
            w, h = im.size
            x, y, bw, bh = f["box"]
            side = 1.9 * max(bw * w, bh * h)
            cx, cy = (x + bw / 2) * w, (y + bh / 2) * h
            face = im.convert("RGB").crop((int(max(0, cx - side / 2)), int(max(0, cy - side / 2)), int(min(w, cx + side / 2)), int(min(h, cy + side / 2))))
        face.thumbnail((400, 400))
        face.save(dest, quality=88)
    return cc._rel(dest)


# ------------------------------------------------------------------ names

NAME_PROMPT = """Who is the guest in this clip of {host}'s podcast? The clip's file name is "{name}". The start of what is said in it:

{text}

Answer with JSON only: {{"guest": "<full name, in Latin letters>"}}. Give only a name that is written in the file name, or clearly
said as the guest's own name. Never guess from the subject, and never answer {host}. If it isn't there, answer {{"guest": ""}}."""


def _name(c: dict, work: Path) -> str:
    """A new guest's name: from the file name if it has someone's folder in it, else Claude reads the name and the words."""
    low = c["name"].lower()
    folders = [x["name"] for x in cc.people() if not x["host"] and not x["name"].startswith(cc.UNKNOWN)]
    hit = next((n for n in sorted(folders, key=len, reverse=True) if n.lower() in low), "")
    if hit:
        return hit
    d = work / "stills"
    d.mkdir(parents=True, exist_ok=True)
    try:
        got = cc._json(cc._ask(d, NAME_PROMPT.format(host=cc.host(), name=c["name"], text=cc.transcript_text(c)[:3000]))).get("guest")
    except cc.CoverProblem:
        return ""
    try:
        name = cc.clean_name(str(got or ""))
    except cc.CoverProblem:
        return ""
    return "" if name.lower() == cc.host().lower() else name


def this_is_host(cid: str, face: int | None, *, background: bool = True) -> dict:
    """The editor clicked on the host. Remember that face, and carry on with every clip that was waiting for the answer. With
    None he isn't in this clip: it goes on without him, and the next clip asks."""
    c = cc.get(cid)
    f = cc.root() / "work" / cid / "stills" / "who.json"
    if c["status"] != "asking" or not f.exists():
        raise cc.CoverProblem("That question was already answered.")
    if face is None:
        cc._update(cid, status="new", faces=[], host_absent=True, message=f"{cc.host()} isn't in this clip. Press Write texts.")
        return cc.status() if cc.busy() else cc.make_these([cid], background=background)
    people = json.loads(f.read_text(encoding="utf-8"))
    if not 0 <= face < len(people):
        raise cc.CoverProblem("Click on one of the faces.")
    remember(cc.host(), people[face])
    with cc._lock:
        st = cc.load()
        ids = [cid] + [x["id"] for x in reversed(st["clips"]) if x["status"] == "asking" and x["id"] != cid]
        for x in st["clips"]:
            if x["id"] in ids:
                x.update(status="new", faces=[], message=f"{cc.host()}'s face is remembered. Press Write texts.")
        cc.save(st)
    return cc.status() if cc.busy() else cc.make_these(ids, background=background)


def rename_guest(c: dict, name: str) -> None:
    """The editor says who the guest in this clip is. The guest's stills from this clip, and the face in them, go to that name.
    A folder left empty by it goes away."""
    old = c.get("guest") or ""
    if old == name:
        return
    with cc._lock:
        cc.scan_photos()
        st = cc.load()
        for v in st["photos"].values():
            s = v.get("still")
            if not s or s.get("clip") != c["sha"]:
                continue
            if v["person"] != cc.host():
                src, folder = cc.root() / v["file"], cc.photos_dir() / name / cc.STILLS
                folder.mkdir(parents=True, exist_ok=True)
                dest = folder / src.name
                src.replace(dest)
                v.update(person=name, file=cc._rel(dest))
            s["guest"] = name
        cc.save(st)
        if old and old != cc.host():
            k = _known(old)
            sigs = k["seen"].pop(c["sha"], [])
            if sigs:
                remember(name, sigs)                 # someone gave the name: kept for good
                _write(old, k)
            if not _all(k):
                _file(old).unlink(missing_ok=True)
            for d in (cc.photos_dir() / old / cc.STILLS, cc.photos_dir() / old):
                if d.is_dir() and not any(x for x in d.iterdir() if x.name != ".DS_Store"):
                    (d / ".DS_Store").unlink(missing_ok=True)
                    d.rmdir()

"""Read-only access to the workspace files.

Nothing in this module writes to the workspace. It reads EIDs, logs, the ID ledger,
the manifest and task folders, and runs the toolkit's own commands (validator,
operator status) into temporary files.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import threading
from functools import lru_cache
from pathlib import Path

from .config import episodes_dir, library, workspace_root

EID_RE = re.compile(r"^(EP_\d{4})_eid_v(\d{4})\.json$")
_lock = threading.Lock()


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------- episodes / EIDs

def episode_ids() -> list[str]:
    d = episodes_dir()
    if not d.is_dir():
        return []
    return sorted(p.name for p in d.iterdir() if p.is_dir() and re.fullmatch(r"EP_\d{4}", p.name))


def episode_dir(ep: str) -> Path:
    if not re.fullmatch(r"EP_\d{4}", ep):
        raise KeyError(ep)
    d = episodes_dir() / ep
    if not d.is_dir():
        raise KeyError(ep)
    return d


def dossier_dir(ep: str) -> Path:
    return episode_dir(ep) / "Episode Intelligence Dossier"


def current_eid_path(ep: str) -> Path | None:
    files = []
    for p in dossier_dir(ep).glob("*_eid_v*.json"):
        m = EID_RE.match(p.name)
        if m and m.group(1) == ep:
            files.append((int(m.group(2)), p))
    return max(files)[1] if files else None


def history_paths(ep: str) -> dict[int, Path]:
    out = {}
    h = dossier_dir(ep) / "history"
    if h.is_dir():
        for p in h.glob("*_eid_v*.json"):
            m = EID_RE.match(p.name)
            if m and m.group(1) == ep:
                out[int(m.group(2))] = p
    cur = current_eid_path(ep)
    if cur:
        out[int(EID_RE.match(cur.name).group(2))] = cur
    return dict(sorted(out.items()))


@lru_cache(maxsize=64)
def _load_json(path: str, mtime: float) -> dict:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def load_json(path: Path) -> dict:
    return _load_json(str(path), path.stat().st_mtime)


def load_eid(ep: str) -> dict:
    p = current_eid_path(ep)
    if not p:
        raise FileNotFoundError(f"No EID file for {ep}")
    return load_json(p)


def config_path(ep: str) -> Path:
    p = dossier_dir(ep) / "validator_config.json"
    return p if p.exists() else library() / "validator_config.json"


# ---------------------------------------------------------------- validator

def _toolkit() -> Path:
    return workspace_root() / "toolkit"


@lru_cache(maxsize=32)
def _run_validator_cached(eid_path: str, eid_sha: str, cfg: str, prev: str | None) -> dict:
    with tempfile.TemporaryDirectory(prefix="pb_validate_") as tmp:
        jpath, rpath = Path(tmp) / "report.json", Path(tmp) / "report.md"
        cmd = [sys.executable, str(_toolkit() / "validate_eid.py"), eid_path, "--config", cfg,
               "--json", str(jpath), "--report", str(rpath)]
        if prev:
            cmd += ["--previous", prev]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        if not jpath.exists():
            raise RuntimeError(f"Validator did not produce a report (exit {proc.returncode}): {proc.stderr[-2000:]}")
        report = json.loads(jpath.read_text(encoding="utf-8"))
        md = rpath.read_text(encoding="utf-8") if rpath.exists() else ""
    return {"report": report, "markdown": md, "exit_code": proc.returncode,
            "stdout": proc.stdout[-4000:], "command": " ".join(Path(c).name if i < 2 else c for i, c in enumerate(cmd))}


def run_validator(ep: str, fresh: bool = False) -> dict:
    """Run validate_eid.py on the current EID with --previous. Writes only to a temp folder."""
    p = current_eid_path(ep)
    if not p:
        raise FileNotFoundError(ep)
    ver = int(EID_RE.match(p.name).group(2))
    prev = history_paths(ep).get(ver - 1)
    args = (str(p), sha256(p), str(config_path(ep)), str(prev) if prev else None)
    with _lock:
        if fresh:
            _run_validator_cached.cache_clear()
        res = _run_validator_cached(*args)
    r = res["report"]
    counts = {
        "base_errors": len(r.get("base_errors", [])),
        "prototype_errors": len(r.get("prototype_errors", [])),
        "errors": len(r.get("errors", [])),
        "warnings": len(r.get("warnings", [])),
        "unresolved": len(r.get("unresolved", [])),
        "proposals": len(r.get("proposals", [])),
    }
    return {**res, "counts": counts, "eid_version": ver, "eid_file": p.name,
            "previous_file": prev.name if prev else None}


STORED_COUNT_RE = {
    "base_errors": r"Base schema errors: \*\*(\d+)\*\*",
    "prototype_errors": r"Prototype-layer errors: \*\*(\d+)\*\*",
    "errors": r"Cross-record errors: \*\*(\d+)\*\*",
    "warnings": r"Warnings: \*\*(\d+)\*\*",
    "unresolved": r"Unresolved dependencies: \*\*(\d+)\*\*",
    "proposals": r"Proposed derived-field updates: \*\*(\d+)\*\*",
}


def stored_report(ep: str, version: int) -> dict | None:
    p = dossier_dir(ep) / "validation reports" / f"eid_v{version:04d}.md"
    if not p.exists():
        return None
    text = p.read_text(encoding="utf-8")
    counts = {}
    for k, rx in STORED_COUNT_RE.items():
        m = re.search(rx, text)
        counts[k] = int(m.group(1)) if m else None
    return {"file": f"validation reports/{p.name}", "markdown": text, "counts": counts}


# ---------------------------------------------------------------- logs

def decision_log(ep: str) -> str:
    p = episode_dir(ep) / "Human Decisions and Approvals" / "decision_log.md"
    return p.read_text(encoding="utf-8") if p.exists() else ""


def defect_log(ep: str) -> list[dict]:
    p = episode_dir(ep) / "Test Log" / "defect_log.csv"
    if not p.exists():
        return []
    with open(p, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def review_pack(ep: str) -> str:
    p = episode_dir(ep) / "Human Decisions and Approvals" / f"{ep}_review_pack.md"
    return p.read_text(encoding="utf-8") if p.exists() else ""


HIST_RE = re.compile(r"^- W(\d{4}) · (\S+) · (.*)$")


def workspace_history() -> dict:
    ws = workspace_root()
    hist = library() / "Workspace History.md"
    rows = []
    if hist.exists():
        for line in hist.read_text(encoding="utf-8").splitlines():
            m = HIST_RE.match(line.strip())
            if m:
                rows.append({"revision": int(m.group(1)), "recorded_at": m.group(2), "note": m.group(3)})
    mp = ws / "WORKSPACE_MANIFEST.json"
    manifest = load_json(mp) if mp.exists() else None
    manifest_sha = sha256(mp) if mp.exists() else None
    if manifest:
        for r in rows:
            if r["revision"] == manifest["revision"]:
                r["manifest_sha256"] = manifest_sha
                r["episodes"] = manifest.get("episodes")
                r["ledger_sha256"] = manifest.get("ledger_sha256")
            if r["revision"] == manifest.get("parent_revision"):
                r["manifest_sha256"] = manifest.get("parent_manifest_sha256")
    return {"rows": list(reversed(rows)), "status": operator_status(),
            "manifest": {k: v for k, v in (manifest or {}).items() if k != "files"} if manifest else None,
            "manifest_sha256": manifest_sha}


def operator_status() -> dict:
    """`operator_kit.py status`: verifies every hash against the manifest. Read-only. Without the work folders of Clip covers and the Carousel Engine (kit_status.py)."""
    ws = workspace_root()
    proc = subprocess.run([sys.executable, str(Path(__file__).with_name("kit_status.py")), str(ws)],
                          capture_output=True, text=True, timeout=120)
    out = proc.stdout.strip()
    m = re.search(r"Workspace revision W(\d+)", out)
    return {"ok": proc.returncode == 0, "exit_code": proc.returncode, "output": out,
            "revision": int(m.group(1)) if m else None}


# ---------------------------------------------------------------- ledger and tasks

def reservation_log() -> list[dict]:
    p = library() / "id_ledger" / "reservation_log.csv"
    if not p.exists():
        return []
    with open(p, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def tasks(ep: str) -> list[dict]:
    base = episode_dir(ep) / "Component Outputs"
    out = []
    if not base.is_dir():
        return out
    open_res = {}
    for r in reservation_log():
        if r.get("episode") == ep and r.get("task") and not r.get("last_id_used"):
            open_res.setdefault(r["task"], []).append(f"{r['prefix']} {r['reserved_range']}")
    for comp in sorted(p for p in base.iterdir() if p.is_dir()):
        for t in sorted(p for p in comp.iterdir() if p.is_dir() and re.fullmatch(r"TSK_\d{4}", p.name)):
            in_dir, out_dir = t / "IN", t / "OUT"
            replies = sorted(x.name for x in in_dir.glob("reply_*_output.json")) if in_dir.is_dir() else []
            receipts = sorted(x.name for x in in_dir.glob("*_RECEIPT.json")) if in_dir.is_dir() else []
            starter = next(iter(sorted(out_dir.glob("*_starter.txt"))), None) if out_dir.is_dir() else None
            reports = sorted(x.name for x in t.glob("*proposal_report.md"))
            task_type = eval_stage = None
            if starter:
                lines = starter.read_text(encoding="utf-8", errors="replace").splitlines()
                for i, ln in enumerate(lines):
                    for hdr in ("TASK TYPE:", "EVALUATION STAGE:"):
                        if ln.strip() == hdr or ln.startswith(hdr + " "):
                            val = ln[len(hdr):].strip() or next((x.strip() for x in lines[i + 1:i + 4] if x.strip()), "")
                            if hdr == "TASK TYPE:" and task_type is None:
                                task_type = val
                            elif hdr == "EVALUATION STAGE:" and eval_stage is None:
                                eval_stage = val
            state = "RECEIVED" if receipts else ("DISPATCHED" if out_dir.is_dir() and any(out_dir.iterdir()) else "RESERVED")
            out.append({
                "task_id": t.name, "component": comp.name, "state": state,
                "task_type": task_type, "evaluation_stage": eval_stage,
                "has_sync": (t / "SYNC.md").exists(), "replies": replies, "receipts": receipts,
                "starter": starter.name if starter else None, "proposal_reports": reports,
                "open_reservations": open_res.get(t.name, []),
            })
    known = {x["task_id"] for x in out}
    for task_id, blocks in open_res.items():
        if task_id not in known:
            out.append({"task_id": task_id, "component": None, "state": "RESERVED", "has_sync": False,
                        "replies": [], "receipts": [], "starter": None, "proposal_reports": [],
                        "open_reservations": blocks})
    return sorted(out, key=lambda x: x["task_id"])


def task_file(ep: str, task_id: str, rel: str) -> Path:
    """Resolve a file inside a task folder, refusing anything outside it."""
    base = (episode_dir(ep) / "Component Outputs").resolve()
    for comp in base.iterdir():
        t = comp / task_id
        if t.is_dir():
            p = (t / rel).resolve()
            if t.resolve() in p.parents and p.is_file():
                return p
    raise KeyError(rel)


# ---------------------------------------------------------------- object history

ID_FIELDS = {
    "reels": "reel_id", "carousels": "carousel_id", "compilations": "compilation_id",
    "quote_versions": "quote_version_id", "slides": "slide_id", "cuts": "cut_id",
    "factual_claims": "claim_id", "content_opportunities": "opportunity_id",
    "sensitivity_flags": "flag_id", "quotes": "quote_id", "qc_records": "qc_id",
    "approvals": "approval_id",
}


def find_record(eid: dict, object_id: str) -> tuple[str, dict] | None:
    for coll, idf in ID_FIELDS.items():
        for r in eid.get(coll) or []:
            if r.get(idf) == object_id:
                return coll, r
    return None


def object_history(ep: str, object_id: str) -> list[dict]:
    """Every distinct state of a record across the EID history snapshots.

    Keyed by content, not object_version: under EP_0001's G-24 convention a status-only
    change does not increment object_version, and those changes must still be visible.
    """
    states: list[dict] = []
    for ver, path in history_paths(ep).items():
        hit = find_record(load_json(path), object_id)
        if not hit:
            continue
        rec = hit[1]
        key = hashlib.sha256(json.dumps(rec, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        if states and states[-1]["_key"] == key:
            states[-1]["last_eid_version"] = ver
            continue
        states.append({"_key": key, "object_version": rec.get("object_version"),
                       "first_eid_version": ver, "last_eid_version": ver, "record": rec})
    for s in states:
        s.pop("_key")
    return states

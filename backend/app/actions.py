"""Milestone 2: editor actions with preview → confirm → run → report.

Every action goes through the same write sequence (master prompt §2):
  1. build a candidate EID (in a temp folder),
  2. validate_eid.py --previous,
  3. reserve the APR/ACT IDs it uses (workspace.py reserve), then workspace.py check-ids,
  4. workspace.py snapshot,
  5. operator_kit.py checkpoint,
and the reservations are closed afterwards.

The candidate is built and validated first, using the IDs the ledger will hand out next
(read-only peek). Only if validation passes are the IDs reserved, so a failing validation
leaves the workspace exactly as it was. The console never decides for the editor, never
batch-approves without listing each item, and never changes verification statuses or QC outcomes.
"""
from __future__ import annotations

import copy
import csv
import datetime
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import uuid
from pathlib import Path
from zoneinfo import ZoneInfo

from . import store
from .config import library, workspace_root

IST = ZoneInfo("Asia/Kolkata")
EDITOR = os.environ.get("PB_EDITOR_NAME", "Shashank Shakya")
COMPONENT = "Operator (human decisions)"
_lock = threading.Lock()
_previews: dict[str, dict] = {}

ASSETS = {"REL": ("reels", "reel_id", "REEL"), "CAR": ("carousels", "carousel_id", "CAROUSEL"),
          "CMP": ("compilations", "compilation_id", "COMPILATION"), "QTV": ("quote_versions", "quote_version_id", "QUOTE_VERSION")}
FLAG_DECISIONS = ["APPROVED", "APPROVED_WITH_MODIFICATIONS", "REJECTED", "ESCALATED"]


class ActionError(Exception):
    """A plain-English reason the action cannot go ahead."""


def now_ist() -> str:
    return datetime.datetime.now(IST).replace(microsecond=0).isoformat()


def _run(args: list[str], cwd: Path | None = None) -> dict:
    # the toolkit stamps times with the local clock; pin it to India time whatever the computer's setting
    env = {**os.environ, "TZ": "Asia/Kolkata"}
    p = subprocess.run([sys.executable, *args], capture_output=True, text=True, timeout=300, cwd=cwd, env=env)
    return {"command": " ".join(Path(a).name if i == 0 else a for i, a in enumerate(args)),
            "exit_code": p.returncode, "output": (p.stdout + p.stderr).strip()[-6000:]}


def _tk(name: str) -> str:
    return str(workspace_root() / "toolkit" / name)


CONVENTION_G24 = ("Versioning convention for {ep} (gap G-24), chosen by the editor before the first status write: "
                  "only content changes increment object_version; workflow-status changes, link fields and derived fields do not. "
                  "Same temporary convention as EP_0001; Document 02 decides at its next revision")


def convention_of(ep: str) -> str | None:
    """The versioning convention recorded for this episode, if any (master prompt: ask before the first status write)."""
    if ep == "EP_0001":
        return "G24"
    p = store.episode_dir(ep) / "Human Decisions and Approvals" / "decision_log.md"
    if p.exists() and "Versioning convention for " + ep in p.read_text(encoding="utf-8"):
        return "G24"
    return None


def _versioning(ep: str, params: dict | None = None) -> str:
    # G-24: only content changes increment object_version. EP_0001's was decided by the editor; a new episode
    # gets one only when the editor chooses it, and that choice is written to its decision log.
    c = convention_of(ep)
    if c:
        return c
    if (params or {}).get("convention") == "G24":
        return "G24_NEW"
    raise ActionError(f"No versioning convention has been chosen for {ep} yet. Choose one before the first status write; "
                      "your choice is recorded in this episode's decision log.")


def _next_free() -> dict[str, int]:
    with open(library() / "id_ledger" / "next_free.csv", newline="", encoding="utf-8") as fh:
        return {r["prefix"]: int(r["next_free_number"]) for r in csv.DictReader(fh)}


def _state_key(ep: str) -> tuple:
    p = store.current_eid_path(ep)
    led = library() / "id_ledger"
    return (store.sha256(p), store.sha256(led / "next_free.csv"), store.sha256(led / "reservation_log.csv"))


# ---------------------------------------------------------------- building changes

class Builder:
    """Accumulates record changes on a deep copy of the EID, using provisional IDs."""

    def __init__(self, ep: str, eid: dict):
        self.ep, self.base, self.eid = ep, eid, copy.deepcopy(eid)
        nf = _next_free()
        self.next = {"APR": nf["APR"], "ACT": nf["ACT"]}
        self.used = {"APR": [], "ACT": []}
        self.changes: list[dict] = []
        self.decisions: list[dict] = []
        self.extra: dict = {}
        self.t = now_ist()

    def _id(self, prefix: str) -> str:
        if prefix not in self.next:
            self.next[prefix], self.used[prefix] = _next_free()[prefix], []
        i = f"{prefix}_{self.next[prefix]:04d}"
        self.next[prefix] += 1
        self.used[prefix].append(i)
        return i

    def find(self, coll: str, idf: str, oid: str) -> dict:
        for r in self.eid.get(coll) or []:
            if r.get(idf) == oid:
                return r
        raise ActionError(f"{oid} is not in this episode's dossier.")

    def set_field(self, rec: dict, oid: str, otype: str, field: str, value):
        before = rec.get(field)
        rec[field] = value
        self.changes.append({"object_id": oid, "object_type": otype, "field": field, "before": before, "after": value,
                             "object_version": rec.get("object_version")})
        return before

    def approval(self, oid: str, otype: str, version: int, kind: str, status: str, conditions: list[str], notes: str | None, role: str) -> str:
        aid = self._id("APR")
        rec = {"approval_id": aid, "episode_id": self.ep, "object_id": oid, "object_type": otype, "object_version": version,
               "approval_type": kind, "approval_status": status, "actor": f"{EDITOR} ({role})", "decision_at": self.t,
               "conditions": conditions, "notes": notes, "revokes_approval_id": None}
        self.eid.setdefault("approvals", []).append(rec)
        self.changes.append({"object_id": aid, "object_type": "APPROVAL", "field": "(new record)", "before": None, "after": rec,
                             "object_version": None})
        return aid

    def activity(self, action: str, oid: str, otype: str, version, prev, new, reason: str, role: str) -> str:
        aid = self._id("ACT")
        rec = {"activity_id": aid, "episode_id": self.ep, "actor": f"{EDITOR} ({role}) via Operator Console",
               "action": action, "object_id": oid, "object_type": otype, "object_version": version,
               "previous_value_reference": prev, "new_value_reference": new, "reason": reason, "task_id": None,
               "failure_category": None, "timestamp": self.t, "notes": None}
        self.eid.setdefault("activity_log", []).append(rec)
        return aid

    def decision(self, decision: str, objects: str, reason: str, related: str):
        self.decisions.append({"decision": decision, "objects": objects, "reason": reason, "related": related})


def _clean_list(items) -> list[str]:
    return [str(x).strip() for x in (items or []) if str(x).strip()]


PIECE_WORDS = {"REEL": ("reel", "reels"), "CAROUSEL": ("carousel", "carousels"),
               "COMPILATION": ("compilation", "compilations"), "QUOTE": ("quote card", "quote cards")}


def _check_piece_limits(b: Builder, items: list[dict]):
    """The editor's per-episode limits (Settings > pieces): count what is already chosen plus this pick."""
    from .engine import plan as engine_plan, settings as engine_settings
    lim = engine_settings.pieces_for(b.ep)
    picked: dict[str, int] = {}
    for fmts in engine_plan.selected_formats(b.eid).values():
        for f in fmts:
            picked[f] = picked.get(f, 0) + 1
    for it in items:
        if it.get("decision") == "SELECT":
            for f in _clean_list(it.get("formats")):
                picked[f] = picked.get(f, 0) + 1
    for f, n in picked.items():
        cap = lim.get(f) or 0
        if cap and n > cap:
            one, many = PIECE_WORDS.get(f, (f.lower(), f.lower() + "s"))
            raise ActionError(f"This episode is set to make at most {cap} {one if cap == 1 else many}, and this choice "
                              f"would make {n}. Untick some, or raise the number under \"How much to make\".")


def build_shortlist(b: Builder, p: dict) -> str:
    """Select or decline opportunities at HUMAN_SHORTLIST (Doc 04 §2.7). One EDITORIAL approval per opportunity."""
    items = p.get("items") or []
    if not items:
        raise ActionError("Pick at least one opportunity.")
    _check_piece_limits(b, items)
    lines = []
    for it in items:
        oid, decision = it.get("opportunity_id"), it.get("decision")
        o = b.find("content_opportunities", "opportunity_id", oid)
        if o.get("recommendation_status") != "UNDER_REVIEW":
            raise ActionError(f"{oid} is {o.get('recommendation_status')}, not UNDER_REVIEW, so it is not waiting for a shortlist decision.")
        v = o.get("object_version")
        note = (it.get("notes") or "").strip() or None
        if decision == "SELECT":
            fmts = _clean_list(it.get("formats"))
            offered = [f["format"] for f in o.get("format_recommendations") or [] if f.get("format") != "COMPILATION"]
            if "COMPILATION" in fmts:
                # Shashank, 2026-12-11: compilations are made across episodes only (Home > Compilations)
                raise ActionError(f"{oid}: compilations aren't made from one episode any more. Make them across episodes "
                                  "from Compilations on the home page.")
            bad = [f for f in fmts if f not in offered]
            if not fmts or bad:
                raise ActionError(f"{oid}: choose formats from its recommendations ({', '.join(offered)}).")
            b.set_field(o, oid, "CONTENT_OPPORTUNITY", "recommendation_status", "ACCEPTED")
            conds = [f"Develop only these format recommendations: {', '.join(fmts)}"] + _clean_list(it.get("conditions"))
            apr = b.approval(oid, "CONTENT_OPPORTUNITY", v, "EDITORIAL", "APPROVED", conds,
                             note or "HUMAN_SHORTLIST development selection (Doc 04 §2.7), made in the Operator Console. "
                             "Recorded on the ACCEPTED version (G-24 convention: no version increment for a status change).", "authorised editor")
            b.activity("OBJECT_UPDATED", oid, "CONTENT_OPPORTUNITY", v, "recommendation_status UNDER_REVIEW",
                       "recommendation_status ACCEPTED (no version increment, G-24 convention)", "HUMAN_SHORTLIST selection by the editor", "authorised editor")
            b.activity("APPROVAL_GRANTED", oid, "CONTENT_OPPORTUNITY", v, None, apr, "HUMAN_SHORTLIST selection: " + ", ".join(fmts), "authorised editor")
            lines.append(f"{oid}: select {', '.join(fmts)}")
        elif decision == "DECLINE":
            b.set_field(o, oid, "CONTENT_OPPORTUNITY", "recommendation_status", "REJECTED")
            apr = b.approval(oid, "CONTENT_OPPORTUNITY", v, "EDITORIAL", "REJECTED", _clean_list(it.get("conditions")),
                             note or "Declined at HUMAN_SHORTLIST (Doc 04 §2.7), in the Operator Console.", "authorised editor")
            b.activity("OBJECT_UPDATED", oid, "CONTENT_OPPORTUNITY", v, "recommendation_status UNDER_REVIEW",
                       f"recommendation_status REJECTED; {apr} (no version increment, G-24 convention)", "HUMAN_SHORTLIST: declined by the editor", "authorised editor")
            lines.append(f"{oid}: decline")
        else:
            raise ActionError(f"{oid}: the decision must be SELECT or DECLINE.")
    b.decision("HUMAN_SHORTLIST: " + "; ".join(lines), ", ".join(i["opportunity_id"] for i in items),
               (p.get("reason") or "").strip() or "Editor's shortlist decision in the Operator Console", ", ".join(b.used["APR"]))
    return "Shortlist decision: " + "; ".join(lines)


def build_approval(b: Builder, p: dict) -> str:
    """Grant an EDITORIAL, PRODUCTION or PUBLICATION approval on one asset's current version."""
    oid, kind = p.get("object_id") or "", p.get("approval_type")
    if kind not in ("EDITORIAL", "PRODUCTION", "PUBLICATION"):
        raise ActionError("Choose EDITORIAL, PRODUCTION or PUBLICATION.")
    meta = ASSETS.get(oid.split("_")[0])
    if not meta:
        raise ActionError(f"{oid} is not a reel, carousel, compilation or quote version.")
    coll, idf, otype = meta
    rec = b.find(coll, idf, oid)
    v = rec.get("object_version")
    existing = [a for a in b.eid.get("approvals") or [] if a["object_id"] == oid and a["approval_type"] == kind
                and a["approval_status"] == "APPROVED" and a["object_version"] == v]
    if existing:
        raise ActionError(f"{oid} v{v} already has an approved {kind} approval ({existing[0]['approval_id']}).")
    from . import approved
    outcome = approved.editorial_outcome(b.ep, b.eid, oid)
    reviewed = kind == "EDITORIAL" and outcome == "HUMAN_REVIEW_REQUIRED"
    if kind == "EDITORIAL" and not approved.ready_for_editor(b.ep, b.eid, oid):
        raise ActionError(f"{oid}'s QC outcome is {outcome or 'not set'}. Doc 04 §2.7: an asset is accepted only after QC PASS or PASS_WITH_NOTES.")
    conds = _clean_list(p.get("conditions"))
    note = (p.get("notes") or "").strip() or f"{kind} approval given in the Operator Console on v{v}."
    if reviewed:  # QC asked for a person's review (Doc 06 HUMAN_REVIEW_REQUIRED): the editor's Approve is that review
        note += f" The editor reviewed QC's HUMAN_REVIEW_REQUIRED outcome on v{v} and accepts the piece as it is."
    apr = b.approval(oid, otype, v, kind, "APPROVED", conds, note, "authorised editor")
    new_ref = apr
    if kind == "EDITORIAL" and rec.get("recommendation_status") == "UNDER_REVIEW":
        b.set_field(rec, oid, otype, "recommendation_status", "ACCEPTED")
        new_ref = f"{apr}; recommendation_status UNDER_REVIEW → ACCEPTED (no version increment, G-24 convention)"
    b.activity("APPROVAL_GRANTED", oid, otype, v, None, new_ref, f"{kind} approval by the editor", "authorised editor")
    b.decision(f"{kind} approval for {oid} v{v}" + (f" with conditions: {'; '.join(conds)}" if conds else ""), oid,
               (p.get("reason") or "").strip() or f"QC outcome {outcome}", apr)
    return f"{kind} approval for {oid} v{v}"


def build_flag_review(b: Builder, p: dict) -> str:
    """Record the editor's or senior reviewer's review of a sensitivity flag (Doc 06 §8.4)."""
    fid, decision = p.get("flag_id"), p.get("review_status")
    if decision not in FLAG_DECISIONS:
        raise ActionError(f"Choose one of: {', '.join(FLAG_DECISIONS)}.")
    notes = (p.get("review_notes") or "").strip()
    if not notes:
        raise ActionError("Write a short review note: it is stored on the flag as review_notes.")
    f = b.find("sensitivity_flags", "flag_id", fid)
    senior = f.get("severity") == "CRITICAL" or f.get("flag_category") in ("POTENTIALLY_DEFAMATORY", "UNVERIFIED_SERIOUS_ALLEGATION")
    role = p.get("role") or ("senior reviewer" if senior else "authorised editor")
    if senior and role != "senior reviewer":
        raise ActionError(f"{fid} is routed to a senior reviewer (Doc 06 §8.4). Review it in the senior-reviewer role.")
    if senior and decision == "ESCALATED":
        raise ActionError(f"{fid} is already with the senior reviewer, so it cannot be escalated further.")
    prev = f.get("review_status")
    v = f.get("object_version")
    b.set_field(f, fid, "SENSITIVITY_FLAG", "review_status", decision)
    b.set_field(f, fid, "SENSITIVITY_FLAG", "review_notes", notes)
    b.activity("OBJECT_UPDATED", fid, "SENSITIVITY_FLAG", v, f"review_status {prev}",
               f"review_status {decision} (no version increment, G-24 convention)", f"Flag review by the {role}", role)
    b.decision(f"Flag review {fid}: {decision}", fid, notes, f"Doc 06 §8.4 ({role})")
    return f"Review of {fid}: {decision}"


BUILDERS = {"shortlist": build_shortlist, "approval": build_approval, "flag_review": build_flag_review}
AFTER_CONFIRM: dict = {}


def _merge_extra(b) -> dict | None:
    """For a task merge: the proposal check, the toolkit merge output and the requests, for the preview."""
    x = getattr(b, "extra", None) or {}
    if "proposal_check" not in x:
        return None
    chk = x["proposal_check"]
    return {"task_id": x.get("task_id"), "rules": {n: v["status"] for n, v in chk["rules"].items()},
            "merge_output": x.get("merge_output"), "applied": x.get("applied"), "left": x.get("left"),
            "records": len(x["combined"]["records"])}


def register(name: str, builder, after=None):
    BUILDERS[name] = builder
    if after:
        AFTER_CONFIRM[name] = after


# ---------------------------------------------------------------- validation helpers

def _validate(ep: str, eid_path: Path, prev: Path, out_dir: Path, write_proposed: bool = False) -> dict:
    args = [_tk("validate_eid.py"), str(eid_path), "--config", str(store.config_path(ep)), "--previous", str(prev),
            "--json", str(out_dir / "report.json"), "--report", str(out_dir / "report.md")]
    if write_proposed:
        args += ["--write-proposed-eid", str(out_dir / "proposed.json")]
    r = _run(args)
    if not (out_dir / "report.json").exists():
        raise ActionError("The validator did not produce a report:\n" + r["output"])
    r["report"] = json.loads((out_dir / "report.json").read_text(encoding="utf-8"))
    r["markdown"] = (out_dir / "report.md").read_text(encoding="utf-8")
    return r


def _key(e: dict) -> tuple:
    return (str(e.get("rule")), e.get("object"), e.get("message"))


def _new_problems(base: dict, cand: dict) -> list[dict]:
    """Errors in the candidate that the current EID does not already have."""
    known = {_key(e) for k in ("base_errors", "prototype_errors", "errors") for e in base.get(k, [])}
    return [{"layer": k, **e} for k in ("base_errors", "prototype_errors", "errors") for e in cand.get(k, []) if _key(e) not in known]


def _counts(rep: dict) -> dict:
    return {k: len(rep.get(k, [])) for k in ("base_errors", "prototype_errors", "errors", "warnings", "unresolved", "proposals")}


# ---------------------------------------------------------------- preview

def _build(ep: str, action: str, params: dict, tmp: Path) -> dict:
    """Builds the candidate with the clock read now, accepts validator-proposed derived fields
    (logged), and validates it with --previous. Writes only inside tmp."""
    cur_path = store.current_eid_path(ep)
    eid = store.load_json(cur_path)
    b = Builder(ep, eid)
    if _versioning(ep, params) == "G24_NEW":
        b.decision(CONVENTION_G24.format(ep=ep), "all EID records", "Master prompt: choose a convention for a new episode before its first status write",
                   "gap G-24; EP_0001 decision log 2026-12-07T12:06:15+05:30")
    summary = BUILDERS[action](b, params)
    b.eid["eid_version"] = eid["eid_version"] + 1
    cand = tmp / f"{ep}_eid_v{eid['eid_version'] + 1:04d}.json"
    cand.write_text(json.dumps(b.eid, indent=2, ensure_ascii=False), encoding="utf-8")
    base_val = store.run_validator(ep)["report"]
    d1 = tmp / "v1"; d1.mkdir()
    val = _validate(ep, cand, cur_path, d1, write_proposed=True)
    proposals = val["report"].get("proposals", [])
    if proposals:
        # Operator-owned step from EP_0001: accept the validator's proposed derived fields, and log it.
        b.eid = json.loads((d1 / "proposed.json").read_text(encoding="utf-8"))
        b.eid["eid_version"] = eid["eid_version"] + 1
        b.activity("STATUS_CHANGED_BY_RULE", ep, "EPISODE", None, "derived fields before this decision",
                   f"{len(proposals)} validator-proposed derived value(s) accepted",
                   "Derived fields recomputed by validate_eid.py after the editor's decision", "authorised editor")
        cand.write_text(json.dumps(b.eid, indent=2, ensure_ascii=False), encoding="utf-8")
        d2 = tmp / "v2"; d2.mkdir()
        val = _validate(ep, cand, cur_path, d2)
    return {"builder": b, "eid": eid, "summary": summary, "cand": cand, "val": val, "proposals": proposals,
            "base_val": base_val, "problems": _new_problems(base_val, val["report"])}


def preview(ep: str, action: str, params: dict) -> dict:
    if action not in BUILDERS:
        raise ActionError(f"Unknown action {action}.")
    _versioning(ep, params)
    with _lock:
        state = _state_key(ep)
        with tempfile.TemporaryDirectory(prefix="pb_preview_") as tmp:
            c = _build(ep, action, params, Path(tmp))
    b, eid, summary, proposals, base_val, problems = c["builder"], c["eid"], c["summary"], c["proposals"], c["base_val"], c["problems"]
    rep = c["val"]["report"]
    pid = uuid.uuid4().hex
    blocks = {k: (v[0], v[-1], len(v)) for k, v in b.used.items() if v}
    result = {
        "preview_id": pid, "episode_id": ep, "action": action, "summary": summary, "params": params,
        "changes": b.changes, "decisions": b.decisions,
        "ids_to_reserve": {k: {"first": s, "last": e, "count": n} for k, (s, e, n) in blocks.items()},
        "new_eid_version": eid["eid_version"] + 1, "timestamp_preview": b.t,
        "derived_proposals": proposals,
        "validation": {"counts": _counts(rep), "before": _counts(base_val), "new_problems": problems,
                       "errors": rep.get("errors", []), "warnings": rep.get("warnings", []), "unresolved": rep.get("unresolved", [])},
        "merge": _merge_extra(b),
        "can_confirm": not problems,
        "blocked_reason": None if not problems else "The change would add validation errors, so it cannot be stored. Nothing has been written.",
    }
    _previews[pid] = {"state": state, "result": result, "action": action, "params": params}
    return result


# ---------------------------------------------------------------- run

def _reserve(ep: str, counts: dict[str, int]) -> dict[str, tuple[str, str]]:
    args = [_tk("workspace.py"), "reserve", str(library()), "--task", "", "--episode", ep, "--component", COMPONENT]
    args += [f"{k}:{n}" for k, n in counts.items()]
    r = _run(args)
    if r["exit_code"] != 0:
        raise ActionError("Reserving IDs failed:\n" + r["output"])
    got = re.findall(r"([A-Z]+)_(\d{4})–[A-Z]+_(\d{4})", r["output"])
    return {p: (f"{p}_{a}", f"{p}_{z}") for p, a, z in got}, r


def _close(ep: str, prefix: str, last: str) -> dict:
    return _run([_tk("workspace.py"), "close", str(library()), "--task", "", "--prefix", prefix, "--last", last])


def _append_decision_log(ep: str, b: Builder, new_version: int):
    p = store.episode_dir(ep) / "Human Decisions and Approvals" / "decision_log.md"
    text = p.read_text(encoding="utf-8") if p.exists() else f"# Decision Log — {ep}\n\n| Date-time | Decision | Object and version | Reason | Decided by | Related |\n|---|---|---|---|---|---|\n"
    lines = text.split("\n")
    idx = next((i for i, l in enumerate(lines) if l.startswith("|---")), None)
    esc = lambda s: str(s).replace("|", "\\|").replace("\n", " ")
    rows = [f"| {b.t} | {esc(d['decision'])} | {esc(d['objects'])} | {esc(d['reason'])} | {EDITOR} (Operator Console) | {esc(d['related'])}; EID v{new_version:04d} |"
            for d in b.decisions]
    if idx is None:
        lines += rows
    else:
        lines[idx + 1:idx + 1] = rows
    p.write_text("\n".join(lines), encoding="utf-8")


def confirm(ep: str, preview_id: str) -> dict:
    pv = _previews.pop(preview_id, None)
    if not pv or pv["result"]["episode_id"] != ep:
        raise ActionError("This preview has expired. Open the action again to get a fresh preview.")
    res = pv["result"]
    if not res["can_confirm"]:
        raise ActionError(res["blocked_reason"])
    steps: list[dict] = []
    with _lock:
        if _state_key(ep) != pv["state"]:
            raise ActionError("The workspace changed after this preview, so nothing was written. Open the action again.")
        ver = res["new_eid_version"]
        with tempfile.TemporaryDirectory(prefix="pb_run_") as tmp:
            tmp = Path(tmp)
            c = _build(ep, pv["action"], pv["params"], tmp)  # same decision, clock read again now
            b, cand, val, problems = c["builder"], c["cand"], c["val"], c["problems"]
            got = {k: (v[0], v[-1], len(v)) for k, v in b.used.items() if v}
            if got != {k: (v["first"], v["last"], v["count"]) for k, v in res["ids_to_reserve"].items()}:
                raise ActionError("The change no longer matches the preview, so nothing was written. Open the action again.")
            steps.append({"step": "1. Build candidate", "ok": True, "output": f"{cand.name}: {c['summary']} (clock {b.t})"})
            steps.append({"step": "2. validate_eid.py --previous", "ok": not problems, "command": val["command"],
                          "exit_code": val["exit_code"], "counts": _counts(val["report"]),
                          "output": "Counts: " + ", ".join(f"{k} {n}" for k, n in _counts(val["report"]).items())
                          + ("" if not problems else "\nNew errors: " + "; ".join(f"rule {e.get('rule')} {e.get('object')}: {e.get('message')}" for e in problems))})
            if problems:
                return {"ok": False, "steps": steps, "problems": problems, "validation": val["report"],
                        "message": "Validation found new errors, so nothing was reserved, snapshotted or checkpointed. The workspace is unchanged."}

            counts = {k: v["count"] for k, v in res["ids_to_reserve"].items()}
            reserved, rr = _reserve(ep, counts)
            steps.append({"step": "3a. workspace.py reserve", "ok": True, "command": rr["command"], "output": rr["output"]})
            mismatch = [k for k, v in res["ids_to_reserve"].items() if reserved.get(k) != (v["first"], v["last"])]
            if mismatch:
                for k in reserved:
                    _close(ep, k, "none")
                raise ActionError("The ledger handed out different IDs than the preview expected; the blocks were retired unused and nothing else was written. Open the action again.")

            ck = _run([_tk("workspace.py"), "check-ids", str(library()), str(cand)])
            steps.append({"step": "3b. workspace.py check-ids", "ok": ck["exit_code"] == 0, **ck})
            if ck["exit_code"] != 0:
                for k in reserved:
                    steps.append({"step": f"close {k} (retired unused)", **_close(ep, k, "none")})
                return {"ok": False, "steps": steps, "message": "check-ids found a problem, so nothing was snapshotted. The reserved IDs were retired unused and are never reused."}

            note = f"Editor action in the Operator Console: {res['summary']}"
            sn = _run([_tk("workspace.py"), "snapshot", str(library()), ep, str(cand), "--note", note[:300]])
            steps.append({"step": "4. workspace.py snapshot", "ok": sn["exit_code"] == 0, **sn})
            if sn["exit_code"] != 0:
                for k in reserved:
                    steps.append({"step": f"close {k} (retired unused)", **_close(ep, k, "none")})
                return {"ok": False, "steps": steps, "message": "The snapshot failed, so the EID is unchanged. The reserved IDs were retired unused."}

            for k, (s, e) in reserved.items():
                steps.append({"step": f"close {k}", **_close(ep, k, e)})
            reports = store.dossier_dir(ep) / "validation reports"
            (reports / f"eid_v{ver:04d}.md").write_text(val["markdown"].replace(str(cand), str(store.current_eid_path(ep))), encoding="utf-8")
            _append_decision_log(ep, b, ver)
            steps.append({"step": "validation report and decision log", "ok": True,
                          "output": f"validation reports/eid_v{ver:04d}.md; decision_log.md (+{len(b.decisions)} row)"})
            if pv["action"] in AFTER_CONFIRM:
                steps.extend(AFTER_CONFIRM[pv["action"]](ep, pv["params"], b, ver))

        cp = _run([str(workspace_root() / "operator" / "operator_kit.py"), "checkpoint", str(workspace_root()), "--note", note[:300]])
        steps.append({"step": "5. operator_kit.py checkpoint", "ok": cp["exit_code"] == 0, **cp})
        st = store.operator_status()
    return {"ok": cp["exit_code"] == 0, "steps": steps, "new_eid_version": ver, "reserved": {k: list(v) for k, v in reserved.items()},
            "validation_counts": _counts(val["report"]), "workspace_revision": st.get("revision"), "manifest_ok": st.get("ok"),
            "message": f"Stored EID v{ver:04d} and checkpoint W{(st.get('revision') or 0):04d}."}

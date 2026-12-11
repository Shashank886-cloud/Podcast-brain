"""Read-only views derived from the EID, the validator report and the logs.

Nothing here decides anything. It groups and labels what the records and the
validator already say, and states where each item comes from.
"""
from __future__ import annotations

import re

from . import store

STAGES = [
    ("REGISTRATION", "Registration"), ("TRANSCRIPT", "Transcript"), ("DISCOVERY", "Discovery"),
    ("SHORTLIST", "Shortlist"), ("DEVELOPMENT", "Development"), ("VERIFICATION", "Verification"),
    ("QC", "QC"), ("REVISION", "Revision"), ("ACCEPTANCE", "Acceptance"),
    ("PRODUCTION", "Production"), ("DISTRIBUTION", "Distribution"), ("PUBLICATION", "Publication"),
]

ASSET_COLLECTIONS = [("reels", "reel_id", "REEL"), ("carousels", "carousel_id", "CAROUSEL"),
                     ("compilations", "compilation_id", "COMPILATION"),
                     ("quote_versions", "quote_version_id", "QUOTE_VERSION")]


def assets(eid: dict) -> list[tuple[str, dict]]:
    out = []
    for coll, idf, kind in ASSET_COLLECTIONS:
        for r in eid.get(coll) or []:
            out.append((kind, r))
    return out


def asset_id(rec: dict) -> str:
    for _, idf, _ in ASSET_COLLECTIONS:
        if idf in rec:
            return rec[idf]
    return "?"


def task_stage(t: dict) -> str:
    comp = t.get("component") or ""
    tt = (t.get("task_type") or "").upper()
    es = (t.get("evaluation_stage") or "").upper()
    if comp == "Input Manager":
        return "REGISTRATION"
    if comp == "Transcript Intelligence":
        return "TRANSCRIPT"
    if comp == "Claim Verification":
        return "VERIFICATION"
    if comp == "Quality Control":
        return "REVISION" if es.startswith("REVISION") else "QC"
    if comp == "Production":
        return "PRODUCTION"
    if comp == "Distribution Intelligence":
        return "DISTRIBUTION"
    if "REVISION" in tt or "SCOPED" in tt:
        return "REVISION"
    if tt.startswith("DISCOVERY"):
        return "DISCOVERY"
    return "DEVELOPMENT"


OUTCOME = {"PASS": "passed", "PASS_WITH_NOTES": "passed with notes", "REVISION_REQUIRED": "needs revision", "FAIL": "failed"}


def _source_files(ep):
    """(folder, name) for each source file the editor has added: media and supplied transcripts."""
    d = store.episode_dir(ep)
    out = []
    for sub in ("Source Media", "Original Transcript"):
        if (d / sub).is_dir():
            out += [(sub, f.name) for f in sorted((d / sub).iterdir())
                    if f.is_file() and not f.name.endswith((".import.json", ".ffprobe.json"))]
    return out


def _human(code):
    if not code:
        return "—"
    s = str(code).lower().replace("_", " ")
    return s[:1].upper() + s[1:]


def _plural(n, word):
    return f"{n} {word}" + ("" if n == 1 else "s")


def _stage(key, status, summary, reason=None, evidence=None):
    return {"key": key, "label": dict(STAGES)[key], "status": status, "summary": summary,
            "reason": reason, "evidence": evidence or []}


def pipeline(ep: str) -> dict:
    eid = store.load_eid(ep)
    tasks = store.tasks(ep)
    by_stage: dict[str, list[dict]] = {}
    for t in tasks:
        by_stage.setdefault(task_stage(t), []).append(t)

    def running(key):
        return [t["task_id"] for t in by_stage.get(key, []) if t["state"] != "RECEIVED"]

    out = []
    sa = eid.get("source_assets") or []
    media = [a for a in sa if (a.get("asset_type") or "").upper() in ("AUDIO_FILE", "VIDEO_FILE", "AUDIO", "VIDEO")
             or "AUDIO" in (a.get("asset_type") or "") or "VIDEO" in (a.get("asset_type") or "")]
    files = _source_files(ep)
    unregistered = files and not sa
    out.append(_stage("REGISTRATION", "DONE" if sa else "NOT_RUN",
                      f"{_plural(len(sa), 'source file')} registered" if sa
                      else f"{_plural(len(files), 'file')} added, waiting for the Input Manager task to register them" if unregistered
                      else "No source file yet",
                      evidence=[a["asset_id"] for a in sa]))

    trvs = eid.get("transcript_versions") or []
    approved = [t for t in trvs if t.get("version_status") == "APPROVED"]
    segs = eid.get("transcript_segments") or []
    if approved:
        out.append(_stage("TRANSCRIPT", "DONE", f"Transcript {approved[-1]['transcript_version_id']} accepted · {len(segs)} segments",
                          evidence=[approved[-1]["transcript_version_id"]]))
    elif trvs:
        out.append(_stage("TRANSCRIPT", "BLOCKED", f"{trvs[-1]['transcript_version_id']} is {trvs[-1].get('version_status')}",
                          reason="Waiting for you to accept the transcript"))
    elif any(f[0] == "Original Transcript" for f in files):
        out.append(_stage("TRANSCRIPT", "NOT_RUN", "Transcript file added, not processed yet"))
    else:
        out.append(_stage("TRANSCRIPT", "BLOCKED", "No transcript yet", reason="Waiting for a transcript"))

    opps = eid.get("content_opportunities") or []
    out.append(_stage("DISCOVERY", "DONE" if opps else ("IN_PROGRESS" if running("DISCOVERY") else "NOT_RUN"),
                      f"{len(opps)} ideas found · {len(eid.get('factual_claims') or [])} claims · "
                      f"{len(eid.get('sensitivity_flags') or [])} sensitivity flags" if opps else "Not run"))

    accepted = [o for o in opps if o.get("recommendation_status") == "ACCEPTED"]
    under = [o for o in opps if o.get("recommendation_status") == "UNDER_REVIEW"]
    if accepted:
        out.append(_stage("SHORTLIST", "DONE", f"{len(accepted)} selected · {len(under)} still waiting for you",
                          evidence=[o["opportunity_id"] for o in accepted]))
    elif opps:
        out.append(_stage("SHORTLIST", "BLOCKED", f"{len(opps)} opportunities waiting",
                          reason="Waiting for your shortlist decision"))
    else:
        out.append(_stage("SHORTLIST", "NOT_RUN", "Not run"))

    al = assets(eid)
    out.append(_stage("DEVELOPMENT", "DONE" if al else ("IN_PROGRESS" if running("DEVELOPMENT") else "NOT_RUN"),
                      ", ".join(_plural(sum(1 for k, _ in al if k == kind), kind.lower().replace('_', ' '))
                                for _, _, kind in ASSET_COLLECTIONS) if al else "Not run"))

    used = set()
    for _, r in al:
        used.update(r.get("claim_ids") or [])
    claims = {c["claim_id"]: c for c in eid.get("factual_claims") or []}
    unchecked_used = sorted(c for c in used if claims.get(c, {}).get("verification_status") in (None, "NOT_CHECKED"))
    if not al:
        out.append(_stage("VERIFICATION", "NOT_RUN", "Not run"))
    elif unchecked_used:
        out.append(_stage("VERIFICATION", "IN_PROGRESS", f"{_plural(len(unchecked_used), 'claim')} used in pieces not fact-checked yet",
                          evidence=unchecked_used))
    else:
        checked = sum(1 for c in claims.values() if c.get("verification_status") not in (None, "NOT_CHECKED"))
        out.append(_stage("VERIFICATION", "DONE", f"All {len(used)} claims used in pieces are fact-checked ({checked} of {len(claims)} overall)"))

    qcs = eid.get("qc_records") or []
    initial = [q for q in qcs if q.get("evaluation_stage") == "INITIAL"]
    revision = [q for q in qcs if q.get("evaluation_stage") == "REVISION"]
    def outcomes(rs):
        return sorted({f"{q['object_id']} {OUTCOME.get(q['qc_outcome'], q['qc_outcome'])}" for q in rs if q.get("qc_outcome")})
    out.append(_stage("QC", "DONE" if initial else ("IN_PROGRESS" if running("QC") else "NOT_RUN"),
                      "First QC: " + "; ".join(outcomes(initial)) if initial else "Not run"))
    out.append(_stage("REVISION", "DONE" if revision and not running("REVISION") else ("IN_PROGRESS" if running("REVISION") else "NOT_RUN"),
                      "Re-check after revision: " + "; ".join(outcomes(revision)) if revision else "Not run"))

    aprs = eid.get("approvals") or []
    def has_apr(obj_id, kind):
        return any(a["object_id"] == obj_id and a["approval_type"] == kind and a["approval_status"] == "APPROVED" for a in aprs)
    ed = [asset_id(r) for _, r in al if has_apr(asset_id(r), "EDITORIAL")]
    out.append(_stage("ACCEPTANCE", "DONE" if ed else "NOT_RUN",
                      f"{_plural(len(ed), 'piece')} accepted by you" if ed else "Not run", evidence=ed))

    prods = eid.get("production_tasks") or []
    if not media:
        out.append(_stage("PRODUCTION", "BLOCKED", f"{_plural(len(prods), 'production job')} planned, none run" if prods else "Not run",
                          reason="No audio supplied", evidence=[p["production_task_id"] for p in prods]))
    else:
        done = [p for p in prods if p.get("production_status") in ("COMPLETED", "COMPLETE", "DONE")]
        out.append(_stage("PRODUCTION", "DONE" if prods and len(done) == len(prods) else ("IN_PROGRESS" if prods else "NOT_RUN"),
                          f"{len(done)} of {len(prods)} production jobs done"))

    dst = eid.get("distribution_assets") or []
    out.append(_stage("DISTRIBUTION", "DONE" if dst else "NOT_RUN", f"{_plural(len(dst), 'distribution post')}" if dst else "Not run"))
    pub = [a for a in aprs if a["approval_type"] == "PUBLICATION" and a["approval_status"] == "APPROVED"]
    out.append(_stage("PUBLICATION", "DONE" if pub else "NOT_RUN",
                      f"{_plural(len(pub), 'publication approval')}" if pub else "No publication approval yet"))

    for s in out:
        s["tasks"] = [t["task_id"] for t in by_stage.get(s["key"], [])]
    return {"episode_id": ep, "processing_status": (eid.get("episode") or {}).get("processing_status"),
            "stages": out, "tasks": [{**t, "stage": task_stage(t)} for t in tasks]}


# ---------------------------------------------------------------- known errors

def known_errors(ep: str, errors: list[dict]) -> list[dict]:
    """Mark validator errors that the defect log records as accepted known errors."""
    accepted = [d for d in store.defect_log(ep) if (d.get("disposition") or "").upper().startswith("ACCEPTED AS KNOWN ERROR")]
    out = []
    for e in errors:
        match = None
        for d in accepted:
            text = " ".join(d.get(k) or "" for k in ("owner", "rule_or_section", "summary", "evidence"))
            if re.search(rf"\brule[- ]?{e.get('rule')}\b", text) and (e.get("object") or "") in text:
                match = d["defect_id"]
                break
        out.append({**e, "accepted_known_error": match})
    return out


def validation(ep: str, fresh: bool = False) -> dict:
    v = store.run_validator(ep, fresh=fresh)
    rep = v["report"]
    stored = store.stored_report(ep, v["eid_version"])
    return {
        "eid_version": v["eid_version"], "eid_file": v["eid_file"], "previous_file": v["previous_file"],
        "exit_code": v["exit_code"], "command": v["command"], "counts": v["counts"],
        "base_errors": rep.get("base_errors", []), "prototype_errors": rep.get("prototype_errors", []),
        "errors": known_errors(ep, rep.get("errors", [])), "warnings": rep.get("warnings", []),
        "unresolved": rep.get("unresolved", []), "proposals": rep.get("proposals", []),
        "rule_status": rep.get("rule_status", {}), "notes": rep.get("notes", []),
        "markdown": v["markdown"], "stored": stored,
        "matches_stored": bool(stored) and stored["counts"] == v["counts"],
    }


# ---------------------------------------------------------------- decisions inbox

def inbox(ep: str) -> list[dict]:
    eid = store.load_eid(ep)
    val = validation(ep)
    items: list[dict] = []

    def add(kind, title, reason, rule, objects, who="Authorised editor", severity=None, note=None):
        items.append({"kind": kind, "title": title, "reason": reason, "rule": rule, "objects": objects,
                      "decided_by": who, "severity": severity, "note": note})

    for t in eid.get("transcript_versions") or []:
        if t.get("version_status") != "APPROVED":
            add("TRANSCRIPT", f"Accept transcript {t['transcript_version_id']}",
                f"Working transcript is {t.get('version_status')}; the transcript stages wait for acceptance.",
                "Doc 04 human gate: accepting the working transcript", [t["transcript_version_id"]])
    if not (eid.get("transcript_versions") or []) and not any(f[0] == "Original Transcript" for f in _source_files(ep)):
        add("TRANSCRIPT", "Transcript missing",
            "The episode can't start without a transcript, because the console doesn't transcribe. Add it on the Sources page, for example from a Google Drive link.",
            "No transcription engine is included", [])

    opps = eid.get("content_opportunities") or []
    under = [o["opportunity_id"] for o in opps if o.get("recommendation_status") == "UNDER_REVIEW"]
    if under:
        add("SHORTLIST", f"{len(under)} ideas waiting for your shortlist decision",
            "Select the formats you want made from each idea, or decline it. Until then they stay waiting.",
            "Doc 04 §2.7: only the editor makes the shortlist decision", under,
            note="Check the decision log: an earlier decision may say why these were left under review.")

    for f in eid.get("sensitivity_flags") or []:
        if f.get("requires_human_review") and f.get("review_status") in (None, "NOT_REVIEWED", "ESCALATED"):
            sev, cat = f.get("severity"), f.get("flag_category")
            if sev == "CRITICAL" or cat in ("POTENTIALLY_DEFAMATORY", "UNVERIFIED_SERIOUS_ALLEGATION"):
                who, rule = "Senior reviewer", "Doc 06 §8.4: CRITICAL, defamatory or serious-allegation flags go to a senior reviewer"
                note = None
            elif sev == "HIGH":
                who, rule, note = "Authorised editor", "Doc 06 §8.4: HIGH flags needing review go to an authorised editor", None
            else:
                who, rule = "Authorised editor", "Doc 06 §8.2 requires_human_review: true"
                note = (f"Doc 06 §8.4's routing table does not cover a {sev} flag that requires review; "
                        "shown here for the authorised editor.")
            add("FLAG_REVIEW", f"Review sensitivity flag: {_human(cat)}", f.get("description", ""), rule,
                [f["flag_id"]] + (f.get("source_claim_ids") or []), who=who, severity=sev, note=note)

    used_in: dict[str, list[str]] = {}
    for _, r in assets(eid):
        for c in r.get("claim_ids") or []:
            used_in.setdefault(c, []).append(asset_id(r))
    aprs = eid.get("approvals") or []
    from .engine import settings as cfg
    for c in eid.get("factual_claims") or []:
        if cfg.skips_fact_check(ep, eid, c):
            continue   # fact-checking is off (Shashank, 2026-12-10), also for claims left over from before
        if c.get("requires_human_review"):
            has = any(a["object_id"] == c["claim_id"] and a["approval_type"] == "FACTUAL_VERIFICATION"
                      and a["approval_status"] == "APPROVED" for a in aprs)
            if not has:
                uses = used_in.get(c["claim_id"], [])
                add("FACTUAL_VERIFICATION", f"Sign off the fact-check for {c['claim_id']}",
                    f"The fact-check found this claim {_human(c.get('verification_status')).lower()}"
                    + (", it is high-impact" if c.get("is_high_impact") else "") + ", and it needs a person to review it.",
                    "Doc 05 / Doc 06 §8.5: a claim that requires human review needs a FACTUAL_VERIFICATION approval before use",
                    [c["claim_id"]], severity="HIGH" if c.get("is_high_impact") else None,
                    note=("Used in: " + ", ".join(uses)) if uses else "Not used in any piece, so nothing is blocked by it yet.")

    for u in val["unresolved"]:
        msg = u.get("message", "")
        kinds = re.findall(r"\b(PRODUCTION|PUBLICATION|EDITORIAL|SENSITIVE_CONTENT|FACTUAL_VERIFICATION):", msg)
        title = " and ".join(_human(k).lower() for k in kinds).capitalize() or "Approval"
        add("APPROVAL", f"{title} approval{'s' if len(kinds) > 1 else ''} needed for {u.get('object')}", msg,
            f"Validator check {u.get('rule')}", [u.get("object")])
        items[-1]["approval_kinds"] = kinds

    for e in val["errors"]:
        add("VALIDATOR_ERROR", f"Validation error on {e.get('object')} (rule {e.get('rule')})", e.get("message", ""),
            f"validate_eid.py rule {e.get('rule')}", [e.get("object")], severity="ERROR",
            note=(f"You accepted this as a known error. See {e['accepted_known_error']} in the defect log."
                  if e.get("accepted_known_error") else None))
    return items


# ---------------------------------------------------------------- episode summary

def episode_summary(ep: str) -> dict:
    eid = store.load_eid(ep)
    e = eid.get("episode") or {}
    speakers = [{"speaker_id": s["speaker_id"], "display_name": s.get("display_name"), "role": s.get("speaker_role")}
                for s in eid.get("speakers") or []]
    try:
        val = validation(ep)
        counts, known = val["counts"], [x["accepted_known_error"] for x in val["errors"] if x.get("accepted_known_error")]
        val_error = None
    except Exception as ex:  # shown as-is, never hidden
        counts, known, val_error = None, [], str(ex)
    ts = store.tasks(ep)
    open_tasks = [t["task_id"] for t in ts if t["state"] != "RECEIVED" or t["open_reservations"]]
    inbox_n = len(inbox(ep))
    hist = store.workspace_history()
    st = hist["status"]
    al = assets(eid)
    return {
        "episode_id": ep, "title": e.get("episode_title"), "podcast_name": e.get("podcast_name"),
        "speakers": speakers, "original_language": e.get("original_language"),
        "languages_present": e.get("languages_present"), "source_type": e.get("source_type"),
        "eid_version": eid.get("eid_version"), "processing_status": e.get("processing_status"),
        "validation": counts, "known_errors": known, "validation_error": val_error,
        "open_tasks": open_tasks, "task_count": len(ts), "inbox_count": inbox_n,
        "workspace_revision": st.get("revision"), "manifest_ok": st.get("ok"),
        "asset_counts": {kind: sum(1 for k, _ in al if k == kind) for _, _, kind in ASSET_COLLECTIONS},
        "accepted_assets": [asset_id(r) for _, r in al if any(
            a["object_id"] == asset_id(r) and a["approval_type"] == "EDITORIAL" and a["approval_status"] == "APPROVED"
            for a in eid.get("approvals") or [])],
    }

"""One piece at a time, in plain words: what it is, what is said in it, what was checked, what it needs.

Read-only. Every sentence is built from the piece's own records; the codes and notes behind each
sentence travel with it under `tech`, for Expert mode.
"""
from __future__ import annotations

import re

from . import change_request, derive, store
from .todo import Namer, _first_sentence

OUTCOME = {"PASS": "It passed its quality check.", "PASS_WITH_NOTES": "It passed its quality check, with small notes.",
           "REVISION_REQUIRED": "Its quality check asked for changes.", "FAIL": "It failed its quality check."}
APPROVAL_LABEL = {"EDITORIAL": "Approve", "PRODUCTION": "OK to make", "PUBLICATION": "OK to post"}
NEEDS = {"REEL": ["EDITORIAL", "PRODUCTION", "PUBLICATION"], "COMPILATION": ["EDITORIAL", "PRODUCTION", "PUBLICATION"],
         "CAROUSEL": ["EDITORIAL", "PUBLICATION"], "QUOTE_VERSION": ["EDITORIAL", "PUBLICATION"]}


def _claim_row(c: dict, pres: dict | None, nm: Namer, signed: bool) -> dict:
    who = nm.people.get(c.get("speaker_id"), "the speaker")
    st = c.get("verification_status")
    mode = (pres or {}).get("presentation_mode")
    needs_sign = c.get("requires_human_review") is True and not signed
    if needs_sign:
        tone, verdict = "amber", "Needs your sign-off on the fact-check before this is posted."
    elif st == "VERIFIED":
        tone, verdict = "green", "Checked: research supports it as said."
    elif st == "PARTIALLY_VERIFIED" and mode == "ATTRIBUTED":
        tone, verdict = "green", f"Fine to post as {who}'s own view. Don't repeat it as a fact in on-screen text or the caption."
    elif st == "PARTIALLY_VERIFIED":
        tone, verdict = "amber", "Only partly supported. Make sure it is shown as their view, not as a fact."
    elif st in ("CONTRADICTED", "UNVERIFIED"):
        tone, verdict = "red", "Research doesn't back this. Keep it only as their opinion, or cut it."
    else:
        tone, verdict = "amber", "Not fact-checked yet."
    backed = _first_sentence(c.get("supported_portion"), 180)
    not_backed = _first_sentence(c.get("unsupported_portion"), 180)
    return {"id": c["claim_id"], "tone": tone, "said": c.get("claim_text"), "who": who, "verdict": verdict,
            "backed": backed or None, "not_backed": not_backed or None,
            "tech": " · ".join(x for x in [c["claim_id"], c.get("claim_type"), st, mode,
                                            "high-impact" if c.get("is_high_impact") else None, (pres or {}).get("notes")] if x)}


def view(ep: str, oid: str) -> dict:
    eid = store.load_eid(ep)
    nm = Namer(eid)
    pieces = [(k, r) for k, r in derive.assets(eid)]
    if oid == "first" and pieces:
        oid = derive.asset_id(pieces[0][1])
    found = next(((k, r) for k, r in pieces if derive.asset_id(r) == oid), None)
    if not found:
        raise KeyError(oid)
    kind, r = found
    v = r.get("object_version")
    claims = {c["claim_id"]: c for c in eid.get("factual_claims") or []}
    aprs = [a for a in eid.get("approvals") or [] if a.get("approval_status") == "APPROVED"]
    signed = {a["object_id"] for a in aprs if a.get("approval_type") == "FACTUAL_VERIFICATION"}
    pres = {p["claim_id"]: p for p in r.get("claim_presentations") or []}
    slides = []
    if kind == "CAROUSEL":
        by_id = {s["slide_id"]: s for s in eid.get("slides") or []}
        for sid in r.get("slide_ids") or []:
            s = by_id.get(sid)
            if s:
                slides.append({"id": sid, "headline": re.sub(r"\*\*(.+?)\*\*", r"\1", s.get("headline") or ""), "body": s.get("body_text") or ""})
                for p in s.get("claim_presentations") or []:
                    pres.setdefault(p["claim_id"], p)
    claim_ids = list(dict.fromkeys((r.get("claim_ids") or []) + list(pres)))
    rows = [_claim_row(claims[c], pres.get(c), nm, c in signed) for c in claim_ids if c in claims]

    qcs = [q for q in eid.get("qc_records") or [] if q.get("object_id") == oid and q.get("qc_type") == "EVALUATION_SUMMARY"]
    cur = [q for q in qcs if str(q.get("object_version")) == str(v)]
    checks = []
    if cur:
        checks.append(OUTCOME.get(cur[-1].get("qc_outcome"), "It has a quality check result."))
        if len(qcs) > 1:
            checks.append(f"It was checked {len(qcs)} times and fixed in between.")
    else:
        checks.append("It hasn't had its quality check yet.")
    if rows:
        checks.append(f"{len(rows)} claim{'s' if len(rows) != 1 else ''} in it fact-checked.")
    if r.get("timestamp_status") == "PROVISIONAL":
        checks.append("Times come from the captions, so check the cut points against the recording.")
    got = {a["approval_type"] for a in aprs if a.get("object_id") == oid and str(a.get("object_version")) == str(v)}
    need = [k for k in NEEDS.get(kind, []) if k not in got]
    if "EDITORIAL" in got:
        checks.append("You have accepted it.")
    asked = change_request.open_for(ep, eid).get(oid)

    order = [derive.asset_id(x) for _, x in pieces]
    i = order.index(oid)
    return {
        "id": oid, "kind": kind, "name": nm.piece(oid), "title": r.get("working_title") or (r.get("quote_text") or "")[:80],
        "when": nm.when(oid), "seconds": r.get("estimated_duration_seconds"),
        "hook": r.get("hook"), "caption": r.get("caption"), "quote": r.get("quote_text") if kind == "QUOTE_VERSION" else None,
        "summary": nm.text(_first_sentence(r.get("central_idea") or r.get("editorial_theme") or r.get("central_question") or r.get("editorial_rationale"), 240)),
        "on_screen": [t.get("text") for t in r.get("on_screen_text") or [] if t.get("text")],
        "slides": slides, "claims": rows, "checks": checks,
        "needs": [{"kind": k, "label": APPROVAL_LABEL[k]} for k in need],
        "asked": asked,
        "tone": "red" if any(c["tone"] == "red" for c in rows) else ("green" if not need else "amber"),
        "prev": order[i - 1] if i > 0 else None, "next": order[i + 1] if i + 1 < len(order) else None,
        "all": [{"id": x, "name": nm.piece(x)} for x in order],
        "tech": f"{oid} v{v} · {kind} · QC {cur[-1].get('qc_evaluation_id') if cur else 'none'} · approvals on this version: "
                f"{', '.join(sorted(got)) or 'none'}",
    }

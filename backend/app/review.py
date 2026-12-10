"""One piece at a time, in plain words: what it is, what is said in it, what was checked, what it needs.

Read-only. Every sentence is built from the piece's own records; the codes and notes behind each
sentence travel with it under `tech`, for Expert mode.
"""
from __future__ import annotations

import re

from . import actions, approved, change_request, derive, making, store
from .todo import Namer, _first_sentence

OUTCOME = {"PASS": "It passed its quality check.", "PASS_WITH_NOTES": "It passed its quality check, with small notes.",
           "REVISION_REQUIRED": "Its quality check asked for changes.", "FAIL": "It failed its quality check.",
           "HUMAN_REVIEW_REQUIRED": "Its quality check found nothing to fix. It asks you to look it over: your Approve is that review.",
           "BLOCKED": "Its quality check is held up. Podcast Brain sorts this out by itself."}
APPROVAL_LABEL = {"EDITORIAL": "Approve", "PRODUCTION": "OK to make", "PUBLICATION": "OK to post"}
from .approved import NEEDS


def _claim_row(c: dict, pres: dict | None, nm: Namer, signed: bool, guest: bool = False) -> dict:
    who = nm.people.get(c.get("speaker_id"), "the speaker")
    st = c.get("verification_status")
    mode = (pres or {}).get("presentation_mode")
    needs_sign = c.get("requires_human_review") is True and not signed
    kind = "checked" if st in ("VERIFIED", "PARTIALLY_VERIFIED", "CONTRADICTED", "UNVERIFIED", "FALSE") else "open"
    if guest and st not in ("VERIFIED", "PARTIALLY_VERIFIED", "CONTRADICTED", "UNVERIFIED", "FALSE"):
        # Shashank's rule: the guest's words are the guest's own story, used as said and not fact-checked
        kind = "guest"
        from .engine import settings as cfg
        if cfg.load().get("fact_check") == "off":
            tone, verdict = "green", (f"{who}'s words, used as said in the episode." if c.get("speaker_id") in nm.people
                                      else "Used as said in the episode.") + " Fact-checking is off."
        elif signed:
            tone, verdict = "green", f"{who}'s own story, signed off. Shown as the guest's words, not checked."
        elif c.get("is_high_impact"):
            tone, verdict = "green", f"{who}'s own story. Podcast Brain signs it off for you when the reel is checked."
        else:
            tone, verdict = "green", f"{who}'s own words. Not fact-checked, by your rule for guests."
    elif needs_sign:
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
    return {"id": c["claim_id"], "tone": tone, "said": c.get("claim_text"), "who": who, "verdict": verdict, "kind": kind,
            "backed": backed or None, "not_backed": not_backed or None,
            "tech": " · ".join(x for x in [c["claim_id"], c.get("claim_type"), st, mode,
                                            "high-impact" if c.get("is_high_impact") else None, (pres or {}).get("notes")] if x)}


CODES = re.compile(r"\s*\(?\b[A-Z]{3}_\d{4}\b\)?")


def _no_codes(text: str | None) -> str | None:
    return re.sub(r"\s+([.,;:])", r"\1", CODES.sub("", text)).strip() if text else text


def build_approve_all(b, p: dict) -> str:
    """Simple mode's one Approve button: every approval the piece still needs, at once, on its current version."""
    oid = p.get("object_id") or ""
    meta = actions.ASSETS.get(oid.split("_")[0])
    if not meta:
        raise actions.ActionError("That isn't a piece that can be approved.")
    rec = b.find(meta[0], meta[1], oid)
    v = rec.get("object_version")
    todo = approved.missing(b.eid, oid)
    if not todo:
        raise actions.ActionError("It's already approved.")
    done = []
    from . import guest_words
    if guest_words.pending(b.ep, b.eid, oid):
        done.append(guest_words.build_guest_words(b, {"object_id": oid}))  # what QC's review asked for, in the editor's name
    done += [actions.build_approval(b, {"object_id": oid, "approval_type": k, 
                                        "notes": "Approved in the Operator Console (Simple mode)."}) for k in todo]
    return "; ".join(done)


actions.register("approve_all", build_approve_all)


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
    from .engine import settings as cfg
    rows = [_claim_row(claims[c], pres.get(c), nm, c in signed, cfg.skips_fact_check(ep, eid, claims[c])) for c in claim_ids if c in claims]

    qcs = [q for q in eid.get("qc_records") or [] if q.get("object_id") == oid and q.get("qc_type") == "EVALUATION_SUMMARY"]
    cur = [q for q in qcs if str(q.get("object_version")) == str(v) and q.get("evaluation_stage") in ("INITIAL", "REVISION", None)]
    carried = None if cur else approved.carried_qc(ep, eid, oid)
    checks = []  # each with ok: True (done, a tick), False (not yet), None (a note)
    outcome = cur[-1].get("qc_outcome") if cur else (carried or {}).get("qc_outcome")
    qc_ok = outcome in ("PASS", "PASS_WITH_NOTES")
    if carried:
        checks.append({"text": "Its last full quality check still stands: only the format, cut times or small text fixes changed. "
                               "A quick technical check runs before cutting.", "ok": True})
    elif cur:
        checks.append({"text": OUTCOME.get(outcome, "It has a quality check result."), "ok": qc_ok})
    else:
        checks.append({"text": "It hasn't had its quality check yet. Claude does that next.", "ok": False})
    n_checked = sum(x["kind"] == "checked" for x in rows)
    n_guest = sum(x["kind"] == "guest" for x in rows)
    n_open = len(rows) - n_checked - n_guest
    if n_checked:
        checks.append({"text": f"{n_checked} fact{'s' if n_checked != 1 else ''} in it checked.", "ok": True})
    if n_guest:
        g = next(x["who"] for x in rows if x["kind"] == "guest")
        from .engine import settings as cfg
        checks.append({"text": (f"{n_guest} claim{'s' if n_guest != 1 else ''} used as said in the episode (fact-checking is off)."
                                if cfg.load().get("fact_check") == "off" else
                                f"{n_guest} thing{'s' if n_guest != 1 else ''} {g} says, used as the guest's own words (your rule for guests)."),
                       "ok": True})
    if n_open:
        checks.append({"text": f"{n_open} fact{'s' if n_open != 1 else ''} still to be checked.", "ok": False})
    if r.get("timestamp_status") == "PROVISIONAL":
        checks.append({"text": "Times come from the captions, so check the cut points against the recording.", "ok": None})
    got = approved.given(eid, oid)
    need = approved.missing(eid, oid)
    said_yes = bool(got)  # any OK from the editor on this version, e.g. a quote card picked and approved before its check
    if not need:
        checks.append({"text": "You've approved it.", "ok": True})
    elif "EDITORIAL" in got:
        checks.append({"text": "You have accepted it.", "ok": True})
    elif said_yes and qc_ok:
        checks.append({"text": "You've said yes to it. One more press of Approve finishes it.", "ok": True})
    elif said_yes:
        checks.append({"text": "You've said yes to it. Your final OK comes once it passes its quality check.", "ok": True})
    # Simple mode: one state and at most one button
    if not need:
        simple = {"state": "approved", "badge": "Approved", "button": None}
    elif outcome == "HUMAN_REVIEW_REQUIRED":
        simple = {"state": "ready", "badge": "Needs your OK", "button": "Approve",
                  "note": "Its check asks you to look it over. Pressing Approve confirms you're happy with it."}
    elif not qc_ok:
        simple = {"state": "waiting", "badge": "You said yes" if said_yes else "Being checked", "button": None,
                  "note": "There's nothing to press yet. Once Claude's quality check passes, an Approve button appears here."}
    else:
        simple = {"state": "ready", "badge": "Needs your OK", "button": "Approve"}
    asked = change_request.open_for(ep, eid).get(oid)

    order = [derive.asset_id(x) for _, x in pieces]
    making_now = making.for_episode(ep, {derive.asset_id(x): x.get("estimated_duration_seconds") for _, x in pieces})
    i = order.index(oid)
    return {
        "id": oid, "kind": kind, "name": nm.piece(oid), "title": r.get("working_title") or (r.get("quote_text") or "")[:80],
        "when": nm.when(oid), "seconds": r.get("estimated_duration_seconds"),
        "hook": r.get("hook"), "caption": r.get("caption"), "quote": r.get("quote_text") if kind == "QUOTE_VERSION" else None,
        "summary": _no_codes(nm.text(_first_sentence(r.get("central_idea") or r.get("editorial_theme") or r.get("central_question") or r.get("editorial_rationale"), 240))),
        "on_screen": [t.get("text") for t in r.get("on_screen_text") or [] if t.get("text")],
        "slides": slides, "claims": rows, "checks": checks,
        "needs": [{"kind": k, "label": APPROVAL_LABEL[k]} for k in need], "simple": simple,
        "asked": asked,
        "tone": "red" if any(c["tone"] == "red" for c in rows) else ("green" if not need else "amber"),
        "prev": order[i - 1] if i > 0 else None, "next": order[i + 1] if i + 1 < len(order) else None,
        "all": [{"id": x, "name": nm.piece(x), "making": making_now.get(x)} for x in order],
        "making": making_now.get(oid),
        "tech": f"{oid} v{v} · {kind} · QC {cur[-1].get('qc_evaluation_id') if cur else 'none'} · approvals on this version: "
                f"{', '.join(sorted(got)) or 'none'}",
    }

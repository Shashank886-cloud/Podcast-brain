"""One answer to "what does this piece still need from the editor?", for the to-do, the Review page and the Approve
button. Before this, the to-do built its approval items from validator messages (including advisory ones), so a piece
the editor had approved could still show "Approve" (Shashank, 2026-12-10: "find a permanent fix to this")."""
from __future__ import annotations

NEEDS = {"REEL": ["EDITORIAL", "PRODUCTION", "PUBLICATION"], "COMPILATION": ["EDITORIAL", "PRODUCTION", "PUBLICATION"],
         "CAROUSEL": ["EDITORIAL", "PUBLICATION"], "QUOTE_VERSION": ["EDITORIAL", "PUBLICATION"]}
KIND_OF = {"REL": "REEL", "CMP": "COMPILATION", "CAR": "CAROUSEL", "QTV": "QUOTE_VERSION"}
COLL = {"REL": ("reels", "reel_id"), "CMP": ("compilations", "compilation_id"), "CAR": ("carousels", "carousel_id"),
        "QTV": ("quote_versions", "quote_version_id")}


def record(eid: dict, oid: str) -> dict | None:
    coll, idf = COLL.get(oid[:3], (None, None))
    return next((r for r in eid.get(coll) or [] if r.get(idf) == oid), None) if coll else None


def given(eid: dict, oid: str) -> set[str]:
    """Approval types the editor has given on the piece's current version."""
    rec = record(eid, oid) or {}
    v = rec.get("object_version")
    return {a["approval_type"] for a in eid.get("approvals") or [] if a.get("object_id") == oid
            and a.get("approval_status") == "APPROVED" and str(a.get("object_version")) == str(v)}


def missing(eid: dict, oid: str) -> list[str]:
    """Approval types this piece still needs, in order. Empty means it is approved."""
    kind = KIND_OF.get(oid[:3])
    if not kind:
        return []
    got = given(eid, oid)
    return [k for k in NEEDS[kind] if k not in got]


def qc_passed(eid: dict, oid: str, ep: str | None = None) -> bool:
    rec = record(eid, oid) or {}
    v = rec.get("object_version")
    sums = [q for q in eid.get("qc_records") or [] if q.get("object_id") == oid and q.get("qc_type") == "EVALUATION_SUMMARY"
            and q.get("evaluation_stage") in ("INITIAL", "REVISION", None) and str(q.get("object_version")) == str(v)]
    if not sums and ep:
        return carried_qc(ep, eid, oid) is not None
    return bool(sums) and sums[-1].get("qc_outcome") in ("PASS", "PASS_WITH_NOTES")


NO_QC = ("QTV",)  # quote cards (Shashank, 2026-12-10: "skip quality checks for the quote cards ... make it a permanent fix")


def skips_qc(oid: str) -> bool:
    return (oid or "")[:3] in NO_QC


def editorial_outcome(ep: str | None, eid: dict, oid: str) -> str | None:
    """The outcome of the piece's full quality check on its current version (or the one carried over to it).
    Quote cards have no quality check: they are ready for the editor as they are."""
    if skips_qc(oid):
        return "PASS"
    rec = record(eid, oid) or {}
    v = rec.get("object_version")
    sums = [q for q in eid.get("qc_records") or [] if q.get("object_id") == oid and q.get("qc_type") == "EVALUATION_SUMMARY"
            and q.get("evaluation_stage") in ("INITIAL", "REVISION", None) and str(q.get("object_version")) == str(v)]
    if sums:
        return sums[-1].get("qc_outcome")
    c = carried_qc(ep, eid, oid) if ep else None
    return c.get("qc_outcome") if c else None


def needs_review(ep: str | None, eid: dict, oid: str) -> bool:
    """QC asked for a person's review: the editor's Approve is that review (Shashank, 2026-12-10)."""
    return editorial_outcome(ep, eid, oid) == "HUMAN_REVIEW_REQUIRED"


def waiting_on_editor(eid: dict, oid: str, ep: str | None = None) -> list[str]:
    """What the to-do should ask for: missing approvals, once the piece has passed its quality check or QC asked for
    the editor's review."""
    return missing(eid, oid) if ready_for_editor(ep, eid, oid) else []


READY = ("PASS", "PASS_WITH_NOTES", "HUMAN_REVIEW_REQUIRED")


def ready_for_editor(ep: str | None, eid: dict, oid: str) -> bool:
    """The one rule for "the editor can approve this now". The to-do's Approve item, the Review page's button and the
    approval itself all use it, so a button is never offered that the approval would refuse (Shashank, 2026-12-10)."""
    return editorial_outcome(ep, eid, oid) in READY


# ---------------------------------------------------------------- the quick technical check (Shashank, 2026-12-10: "YES")
# A change to format or timing (or the small text fixes a check asked for) doesn't send a piece through a full quality
# check again: the last full check carries over, and the quick check before cutting looks at what changed.
SUBSTANCE = ("cut_ids", "working_title", "hook", "central_idea", "central_question", "opportunity_id", "quote_text",
             "slide_ids", "source_segment_ids", "segment_ids")
TEXT = ("caption", "on_screen_text", "proposed_script", "original_transcript")
_prev_cache: dict = {}


def _previous(ep: str, oid: str, v: int) -> tuple[dict, dict] | None:
    """The piece at version v-1 and the dossier it was in (newest snapshot that has it)."""
    from . import store
    key = (ep, oid, v)
    if key in _prev_cache:
        return _prev_cache[key]
    found = None
    for _, p in sorted(store.history_paths(ep).items(), reverse=True):
        e = store.load_json(p)
        r = record(e, oid)
        if r and r.get("object_version") == v - 1:
            found = (r, e)
            break
        if r and (r.get("object_version") or 0) < v - 1:
            break
    _prev_cache[key] = found
    return found


def light_change(ep: str, eid: dict, oid: str) -> list[str] | None:
    """The fields that changed from the previous version, if the change is only format, timing or small text fixes;
    None if the substance changed (different clips, headline or idea), or there is no previous version."""
    cur = record(eid, oid) or {}
    v = cur.get("object_version") or 0
    prev = _previous(ep, oid, v) if v > 1 else None
    if not prev:
        return None
    old, old_eid = prev
    changed = sorted(k for k in set(cur) | set(old) if cur.get(k) != old.get(k))
    if any(k in SUBSTANCE for k in changed):
        return None
    cuts, old_cuts = ({c.get("cut_id"): c for c in e.get("cuts") or []} for e in (eid, old_eid))
    for c in cur.get("cut_ids") or []:
        a, b = cuts.get(c) or {}, old_cuts.get(c) or {}
        if a.get("source_segment_ids") != b.get("source_segment_ids"):
            return None  # a different moment of the episode
    return [k for k in changed if k in TEXT]


def carried_qc(ep: str, eid: dict, oid: str) -> dict | None:
    """The last full quality check, carried over to the current version after a light change. None otherwise."""
    rec = record(eid, oid) or {}
    v = rec.get("object_version")
    sums = [q for q in eid.get("qc_records") or [] if q.get("object_id") == oid and q.get("qc_type") == "EVALUATION_SUMMARY"
            and q.get("evaluation_stage") in ("INITIAL", "REVISION", None)]
    if any(q.get("object_version") == v for q in sums):
        return None  # this version has its own check
    prev = [q for q in sums if q.get("object_version") == (v or 0) - 1]
    if not prev or prev[-1].get("qc_outcome") not in ("PASS", "PASS_WITH_NOTES"):
        return None
    if light_change(ep, eid, oid) is None:
        return None
    return {**prev[-1], "carried_over_to_version": v}

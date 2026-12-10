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


def qc_passed(eid: dict, oid: str) -> bool:
    rec = record(eid, oid) or {}
    v = rec.get("object_version")
    sums = [q for q in eid.get("qc_records") or [] if q.get("object_id") == oid and q.get("qc_type") == "EVALUATION_SUMMARY"
            and str(q.get("object_version")) == str(v)]
    return bool(sums) and sums[-1].get("qc_outcome") in ("PASS", "PASS_WITH_NOTES")


def waiting_on_editor(eid: dict, oid: str) -> list[str]:
    """What the to-do should ask for: missing approvals, only once the piece has passed its quality check."""
    return missing(eid, oid) if qc_passed(eid, oid) else []

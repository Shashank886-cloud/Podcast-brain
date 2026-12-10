"""The editor's sign-off that a guest's high-impact claims are used as the guest's own story, not fact-checked.

Shashank's rule (Settings → Fact-checking: not the guest): anything the guest says is the guest's own view and content
for the show. Doc 05 §5A.2 still wants a high-impact claim verified before an ATTRIBUTED use, so QC returns
HUMAN_REVIEW_REQUIRED. This records the person's decision the documents ask for: a FACTUAL_VERIFICATION approval per
claim, in the editor's name, saying it is used as the guest's words. The claim's verification_status stays as it is.
"""
from __future__ import annotations

from . import actions, store
from .engine import settings as cfg

DONE = ("VERIFIED", "PARTIALLY_VERIFIED", "FALSE", "UNVERIFIABLE", "OPINION_NOT_VERIFIABLE")


def _signed(eid: dict, c: dict, piece: str | None = None) -> bool:
    """Signed off on this claim version, for this version of the piece (QC asks per piece version)."""
    return any(a.get("object_id") == c["claim_id"] and a.get("approval_type") == "FACTUAL_VERIFICATION"
               and a.get("approval_status") == "APPROVED" and a.get("object_version") == c.get("object_version")
               and (piece is None or piece in (a.get("notes") or ""))
               for a in eid.get("approvals") or [])


def pending(ep: str, eid: dict, oid: str) -> list[dict]:
    """The guest's high-impact claims this piece uses as the guest's words that nobody has signed off yet."""
    meta = actions.ASSETS.get(oid.split("_")[0])
    rec = next((r for r in eid.get(meta[0]) or [] if r.get(meta[1]) == oid), None) if meta else None
    if not rec:
        return []
    pres = {p["claim_id"]: p for p in rec.get("claim_presentations") or []}
    for sl in (eid.get("slides") or []) if oid.startswith("CAR") else []:
        if sl.get("slide_id") in (rec.get("slide_ids") or []):
            for p in sl.get("claim_presentations") or []:
                pres.setdefault(p["claim_id"], p)
    claims = {c["claim_id"]: c for c in eid.get("factual_claims") or []}
    off = cfg.load().get("fact_check") == "off"
    out = []
    for cid in dict.fromkeys((rec.get("claim_ids") or []) + list(pres)):
        c = claims.get(cid)
        if not c or (c.get("verification_status") in DONE
                     and c.get("verified_claim_version") in (None, c.get("object_version"))):
            continue  # checked, and the check is for this version of the claim
        mode = (pres.get(cid) or {}).get("presentation_mode")
        if off and mode == "ASSERTED":
            pass  # the show's own text: with fact-checking off it is signed off as said (QC still checks it matches)
        elif not c.get("is_high_impact") or mode not in (None, "ATTRIBUTED"):
            continue
        if cfg.skips_fact_check(ep, eid, c) and not _signed(eid, c, f"{oid} v{rec.get('object_version')}"):
            out.append(c)
    return out


def build_guest_words(b, p: dict) -> str:
    oid = p.get("object_id") or ""
    todo = pending(b.ep, b.eid, oid)
    if not todo:
        raise actions.ActionError("There's nothing left to sign off on this piece.")
    names = {s["speaker_id"]: s.get("display_name") for s in b.eid.get("speakers") or []}
    who = names.get(todo[0].get("speaker_id")) or "the guest"
    off = cfg.load().get("fact_check") == "off"
    meta = actions.ASSETS.get(oid.split("_")[0])
    pv = next((r.get("object_version") for r in b.eid.get(meta[0]) or [] if r.get(meta[1]) == oid), None) if meta else None
    oid_v = f"{oid} v{pv}"
    for c in todo:
        spk = names.get(c.get("speaker_id"))
        if off:
            note = (f"Used as said in the episode{f' by {spk}' if spk else ''}, not fact-checked: the editor has switched "
                    f"fact-checking off. Signed off for {oid_v}.")
            cond = [f"Attributed to {spk}; never stated as fact in the show's voice" if spk else "Must match what was said in the episode"]
        else:
            note = (f"Used as {who}'s own words, attributed to {who}, not fact-checked: the editor's rule is that what the guest says "
                    f"is the guest's own view and content for the show. Signed off for {oid_v}.")
            cond = [f"Attributed to {who} only; never stated as fact in the show's voice"]
        apr = b.approval(c["claim_id"], "FACTUAL_CLAIM", c.get("object_version"), "FACTUAL_VERIFICATION", "APPROVED",
                         cond, note, "authorised editor")
        b.activity("APPROVAL_GRANTED", c["claim_id"], "FACTUAL_CLAIM", c.get("object_version"), None, apr,
                   f"Guest's own story, signed off for {oid}", "authorised editor")
    b.decision(f"{len(todo)} of {who}'s claims in {oid} used as {who}'s own words, not fact-checked",
               ", ".join(c["claim_id"] for c in todo), "Editor's rule: the guest's words are the guest's own view (Settings → Fact-checking)",
               oid)
    if off:
        return f"Signed off {len(todo)} claim(s) in {oid} as said in the episode (fact-checking is off)"
    return f"Signed off {len(todo)} of {who}'s claims in {oid} as {who}'s own words"


actions.register("guest_words_ok", build_guest_words)

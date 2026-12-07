"""Read-only search across an episode's records and logs.

Every word in the query must appear (case-insensitive) somewhere in the record.
Text is matched as stored: Devanagari and Hinglish are not transliterated.
"""
from __future__ import annotations

import re
import unicodedata

from . import store

LIMIT_PER_KIND = 25


def _norm(s: str) -> str:
    return unicodedata.normalize("NFC", s).casefold()


def _snippet(text: str, words: list[str], width: int = 180) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    low = _norm(text)
    pos = min((low.find(w) for w in words if low.find(w) >= 0), default=0)
    start = max(0, pos - width // 3)
    end = min(len(text), start + width)
    # never cut inside a word: that would split Devanagari letters from their vowel signs
    if start:
        sp = text.rfind(" ", 0, start)
        start = sp + 1 if sp >= 0 else 0
    if end < len(text):
        sp = text.find(" ", end)
        end = sp if sp >= 0 else len(text)
    return ("…" if start else "") + text[start:end] + ("…" if end < len(text) else "")


def _first_seg(ep: str, rec: dict, field: str = "source_segment_ids") -> str:
    segs = rec.get(field) or []
    return f"/ep/{ep}/transcript#{segs[0]}" if segs else f"/ep/{ep}/transcript"


def _records(ep: str, eid: dict):
    """Yield (kind, label, id, title, [texts...], href)."""
    spk = {s["speaker_id"]: s.get("display_name") or s["speaker_id"] for s in eid.get("speakers") or []}

    for s in eid.get("transcript_segments") or []:
        who = spk.get(s.get("speaker_id"), "No speaker")
        yield ("segment", "Transcript", s["segment_id"], who, [s.get("original_text") or "", who],
               f"/ep/{ep}/transcript#{s['segment_id']}")
    for o in eid.get("content_opportunities") or []:
        yield ("opportunity", "Ideas", o["opportunity_id"], o.get("working_title") or "",
               [o.get("working_title"), o.get("description"), o.get("audience_question"), o.get("editorial_reasoning")],
               f"/ep/{ep}/opportunities#{o['opportunity_id']}")
    for coll, idf, label in (("reels", "reel_id", "Reel"), ("carousels", "carousel_id", "Carousel"),
                             ("compilations", "compilation_id", "Compilation")):
        for r in eid.get(coll) or []:
            texts = [r.get(k) for k in ("working_title", "hook", "central_question", "central_idea", "proposed_script",
                                        "caption", "editorial_theme", "editorial_rationale", "editing_notes")]
            for ost in r.get("on_screen_text") or []:
                texts.append(ost.get("text") if isinstance(ost, dict) else str(ost))
            yield ("asset", "Pieces", r[idf], f"{label}: {r.get('working_title') or ''}", texts, f"/ep/{ep}/assets/{r[idf]}")
    for sl in eid.get("slides") or []:
        yield ("asset", "Pieces", sl["slide_id"], f"Slide {sl.get('slide_number', '')} of {sl.get('carousel_id')}".replace("  ", " "),
               [sl.get("headline"), sl.get("body_text"), sl.get("visual_direction")], f"/ep/{ep}/assets/{sl.get('carousel_id')}")
    for q in eid.get("quote_versions") or []:
        yield ("asset", "Pieces", q["quote_version_id"], f"Quote card ({str(q.get('version_type', '')).lower()})",
               [q.get("quote_text"), q.get("editorial_rationale")], f"/ep/{ep}/assets/{q['quote_version_id']}")
    for q in eid.get("quotes") or []:
        yield ("quote", "Quotes", q["quote_id"], spk.get(q.get("speaker_id"), "Quote"),
               [q.get("original_text"), q.get("context_note")], _first_seg(ep, q))
    for c in eid.get("factual_claims") or []:
        yield ("claim", "Claims", c["claim_id"], spk.get(c.get("speaker_id"), "Claim"),
               [c.get("claim_text"), c.get("claim_context")], f"/ep/{ep}/claims/{c['claim_id']}")
    for f in eid.get("sensitivity_flags") or []:
        yield ("flag", "Sensitivity flags", f["flag_id"], str(f.get("flag_category", "")).replace("_", " ").capitalize(),
               [f.get("description")], f"/ep/{ep}/transcript?q={f['flag_id']}")
    for s in eid.get("stories") or []:
        yield ("story", "Stories, insights and topics", s["story_id"], s.get("title") or "", [s.get("title"), s.get("summary")], _first_seg(ep, s))
    for i in eid.get("insights") or []:
        yield ("story", "Stories, insights and topics", i["insight_id"], i.get("insight_title") or "",
               [i.get("insight_title"), i.get("insight_description"), i.get("underlying_argument")], _first_seg(ep, i))
    for t in eid.get("topics") or []:
        yield ("story", "Stories, insights and topics", t["topic_id"], t.get("topic_name") or "",
               [t.get("topic_name"), t.get("description")], _first_seg(ep, t, "related_segment_ids"))
    for a in eid.get("activity_log") or []:
        yield ("log", "Logs", a["activity_id"], f"Activity: {a.get('action', '')} on {a.get('object_id', '')}",
               [a.get("reason"), a.get("notes"), a.get("actor"), a.get("action")], f"/ep/{ep}/logs?tab=activity#{a['activity_id']}")
    try:
        for d in store.defect_log(ep):
            yield ("log", "Logs", d.get("defect_id", ""), f"Defect: {d.get('summary', '')}",
                   [d.get("summary"), d.get("evidence"), d.get("expected"), d.get("actual"), d.get("disposition"), d.get("notes")],
                   f"/ep/{ep}/logs?tab=defects#{d.get('defect_id', '')}")
    except FileNotFoundError:
        pass
    try:
        for n, line in enumerate(store.decision_log(ep).splitlines()):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if line.startswith("|") and len(cells) >= 3 and re.match(r"\d{4}-\d\d-\d\dT", cells[0]):
                yield ("log", "Logs", "", f"Decision, {cells[0][:16].replace('T', ' ')}", cells[1:], f"/ep/{ep}/logs?tab=decisions")
    except FileNotFoundError:
        pass


ORDER = ["Pieces", "Ideas", "Claims", "Sensitivity flags", "Quotes", "Transcript", "Stories, insights and topics", "Logs"]


def search(q: str, episodes: list[str]) -> dict:
    words = [_norm(w) for w in q.split() if w.strip()]
    groups: dict[str, list] = {}
    totals: dict[str, int] = {}
    if not words:
        return {"query": q, "total": 0, "groups": []}
    for ep in episodes:
        eid = store.load_eid(ep)
        for kind, label, rid, title, texts, href in _records(ep, eid):
            body = " ".join(t for t in texts if t)
            hay = _norm(f"{rid} {title} {body}")
            if not all(w in hay for w in words):
                continue
            exact = any(w == _norm(rid) for w in words)
            totals[label] = totals.get(label, 0) + 1
            groups.setdefault(label, []).append({
                "episode_id": ep, "kind": kind, "id": rid, "title": title if len(title) <= 140 else title[:139] + "…",
                "snippet": _snippet(body, words), "href": href, "exact": exact,
            })
    out = []
    for label in ORDER:
        if label in groups:
            items = sorted(groups[label], key=lambda x: not x["exact"])
            out.append({"label": label, "total": totals[label], "items": items[:LIMIT_PER_KIND]})
    out.sort(key=lambda g: not g["items"][0]["exact"])  # a group holding the exact ID comes first
    return {"query": q, "total": sum(totals.values()), "groups": out}

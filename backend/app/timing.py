"""Where each piece sits in the episode: start and end times, read from the records.

Nothing is invented here. Times come from the cut records (source_start_ms /
source_end_ms) or from the transcript segments the piece was built from. When a
segment has a start but no end (supplied captions usually carry start times
only), its end is taken as the start of the next timed segment in transcript
order and marked as a guess. Segments with no time at all are listed, not
filled in.
"""
from __future__ import annotations

import csv
import io

from . import derive


def segments_in_order(eid: dict) -> list[dict]:
    trv_id = (eid.get("episode") or {}).get("current_transcript_version_id")
    trv = next((t for t in eid.get("transcript_versions") or [] if t.get("transcript_version_id") == trv_id), None)
    by_id = {s["segment_id"]: s for s in eid.get("transcript_segments") or []}
    if not trv:
        return sorted(by_id.values(), key=lambda s: (s.get("start_ms") is None, s.get("start_ms") or 0, s["segment_id"]))
    order = sorted(trv.get("segment_membership") or [], key=lambda m: m["order_index"])
    return [by_id[m["segment_id"]] for m in order if m["segment_id"] in by_id]


def _media_duration(eid: dict) -> int | None:
    for a in eid.get("source_assets") or []:
        if "TRANSCRIPT" not in str(a.get("asset_type")) and a.get("duration_ms"):
            return int(a["duration_ms"])
    return None


class Timeline:
    """Per-segment times and transcript positions for one EID."""

    def __init__(self, eid: dict):
        self.order = segments_in_order(eid)
        self.pos = {s["segment_id"]: i for i, s in enumerate(self.order)}
        self.times: dict[str, dict] = {}
        dur = _media_duration(eid)
        for i, s in enumerate(self.order):
            start, end, guessed = s.get("start_ms"), s.get("end_ms"), False
            if start is not None and end is None:
                nxt = next((t.get("start_ms") for t in self.order[i + 1:] if t.get("start_ms") is not None), None)
                if nxt is not None and nxt > start:
                    end, guessed = nxt, True
                elif dur and dur > start:
                    end, guessed = dur, True
            self.times[s["segment_id"]] = {"start_ms": start, "end_ms": end, "end_guessed": guessed,
                                           "status": s.get("timestamp_status")}

    def ranges(self, seg_ids) -> tuple[list[dict], list[str]]:
        """Group segments that follow each other in the transcript into one range each."""
        known = sorted({s for s in seg_ids or [] if s in self.pos}, key=self.pos.get)
        groups: list[list[str]] = []
        for sid in known:
            if groups and self.pos[sid] == self.pos[groups[-1][-1]] + 1:
                groups[-1].append(sid)
            else:
                groups.append([sid])
        out, untimed = [], [s for s in seg_ids or [] if s not in self.pos or self.times[s]["start_ms"] is None]
        for g in groups:
            timed = [self.times[s] for s in g if self.times[s]["start_ms"] is not None]
            if not timed:
                continue
            last = next((self.times[s] for s in reversed(g) if self.times[s]["start_ms"] is not None))
            end = last["end_ms"]
            out.append({"start_ms": min(t["start_ms"] for t in timed), "end_ms": end,
                        "end_guessed": bool(last["end_guessed"]) if end is not None else False,
                        "provisional": any(t["status"] != "VERIFIED" for t in timed),
                        "segment_ids": g, "from": "segments"})
        return out, untimed


def merge(ranges: list[dict]) -> list[dict]:
    """Join ranges that overlap or touch, in time order (for the whole-piece view)."""
    out: list[dict] = []
    for r in sorted(ranges, key=lambda r: r["start_ms"]):
        p = out[-1] if out else None
        if p and p["end_ms"] is not None and r["start_ms"] <= p["end_ms"]:
            if r["end_ms"] is not None and r["end_ms"] >= p["end_ms"]:
                p["end_ms"], p["end_guessed"] = r["end_ms"], r["end_guessed"]
            p["provisional"] = p["provisional"] or r["provisional"]
            p["segment_ids"] = p["segment_ids"] + [s for s in r["segment_ids"] if s not in p["segment_ids"]]
        else:
            out.append({**r, "segment_ids": list(r["segment_ids"])})
    return out


def _summary(ranges: list[dict], untimed: list[str], segs: list[str]) -> dict:
    ranges = merge(ranges)
    starts = [r["start_ms"] for r in ranges]
    ends = [r["end_ms"] for r in ranges if r["end_ms"] is not None]
    return {"ranges": ranges, "first_ms": min(starts) if starts else None, "last_ms": max(ends) if ends else None,
            "untimed_segment_ids": untimed, "segment_ids": list(segs or []),
            "timed": bool(ranges), "approx": any(r["end_guessed"] or r["provisional"] for r in ranges)}


def cut_span(tl: Timeline, cut: dict) -> dict:
    segs = cut.get("source_segment_ids") or []
    ranges, untimed = tl.ranges(segs)
    s, e = cut.get("source_start_ms"), cut.get("source_end_ms")
    if s is not None:
        # The cut record's own times win; a missing end falls back to the segments' end.
        seg_end = max((r["end_ms"] for r in ranges if r["end_ms"] is not None), default=None)
        last_guess = bool(ranges and ranges[-1]["end_guessed"])
        ranges = [{"start_ms": s, "end_ms": e if e is not None else seg_end,
                   "end_guessed": e is None and seg_end is not None and last_guess,
                   "provisional": cut.get("timestamp_status") != "VERIFIED", "segment_ids": list(segs), "from": "cut"}]
        untimed = []
    return {"id": cut.get("cut_id"), **_summary(ranges, untimed, segs)}


def _parts_summary(parts: list[dict], segs: list[str]) -> dict:
    ranges = [r for p in parts for r in p["ranges"]]
    untimed = [s for p in parts for s in p["untimed_segment_ids"]]
    out = _summary(ranges, untimed, segs)
    out["parts"] = parts
    return out


def timings(eid: dict) -> dict[str, dict]:
    """object id -> where it sits in the episode. Covers cuts, the four piece kinds, slides, opportunities and quotes."""
    tl = Timeline(eid)
    cuts = {c["cut_id"]: c for c in eid.get("cuts") or []}
    out: dict[str, dict] = {cid: cut_span(tl, c) for cid, c in cuts.items()}

    def plain(rec: dict, idf: str) -> dict:
        segs = rec.get("source_segment_ids") or []
        return {"id": rec[idf], **_summary(*tl.ranges(segs), segs)}

    for coll in ("reels", "compilations"):
        idf = "reel_id" if coll == "reels" else "compilation_id"
        for r in eid.get(coll) or []:
            parts = [out[c] for c in r.get("cut_ids") or [] if c in out]
            out[r[idf]] = {"id": r[idf], **(_parts_summary(parts, r.get("source_segment_ids") or []) if parts
                                              else plain(r, idf))}
    slides = {s["slide_id"]: s for s in eid.get("slides") or []}
    for s in slides.values():
        out[s["slide_id"]] = plain(s, "slide_id")
    for c in eid.get("carousels") or []:
        # A carousel shows the whole stretch it draws on; each slide's own times sit under parts.
        base = plain(c, "carousel_id")
        base["parts"] = [out[s] for s in c.get("slide_ids") or [] if s in out]
        out[c["carousel_id"]] = base
    for coll, idf in (("quote_versions", "quote_version_id"), ("quotes", "quote_id"),
                      ("content_opportunities", "opportunity_id"), ("distribution_assets", "distribution_asset_id")):
        for r in eid.get(coll) or []:
            if idf in r and (r.get("source_segment_ids") or r.get("cut_ids")):
                if r.get("cut_ids"):
                    parts = [out[c] for c in r["cut_ids"] if c in out]
                    out[r[idf]] = {"id": r[idf], **_parts_summary(parts, r.get("source_segment_ids") or [])}
                else:
                    out[r[idf]] = plain(r, idf)
    return out


def clock(ms: int | None) -> str:
    if ms is None:
        return ""
    s = int(ms) // 1000
    h, m, sec = s // 3600, s % 3600 // 60, s % 60
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


def range_text(r: dict) -> str:
    if r["end_ms"] is None:
        return f"from {clock(r['start_ms'])} (end not known)"
    return f"{clock(r['start_ms'])} to {'about ' if r['end_guessed'] else ''}{clock(r['end_ms'])}"


def as_csv(eid: dict) -> str:
    """One row per piece and per cut or slide inside it, for the video editor."""
    t = timings(eid)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["piece", "piece_id", "part", "part_id", "start", "end", "end_is_a_guess", "times_need_checking",
                "start_ms", "end_ms", "segment_ids"])
    for kind, rec in derive.assets(eid):
        pid = derive.asset_id(rec)
        sp = t.get(pid)
        if not sp:
            continue
        rows = [(p.get("id"), p) for p in sp.get("parts") or []] or [("", sp)]
        for part_id, p in rows:
            label = "cut" if str(part_id).startswith("CUT_") else "slide" if str(part_id).startswith("SLD_") else ""
            if not p["ranges"]:
                w.writerow([kind.lower(), pid, label, part_id, "", "", "", "", "", "", " ".join(p["segment_ids"])])
            for r in p["ranges"]:
                w.writerow([kind.lower(), pid, label, part_id, clock(r["start_ms"]), clock(r["end_ms"]),
                            "yes" if r["end_guessed"] else "no", "yes" if r["provisional"] else "no",
                            r["start_ms"], r["end_ms"] if r["end_ms"] is not None else "", " ".join(r["segment_ids"])])
    return buf.getvalue()

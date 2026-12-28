"""Build a task package the way EP_0001's packages were built by hand.

A package is: the filled task starter (Kit 03), a task-scoped records extract, the EID snapshot
(added by operator_kit.py transfer), and any working files. The engine only states facts it can
compute from the files and the dossier; it never writes editorial judgement into a starter.
Anything the editor wants to tell the agent goes in through "notes for the agent"."""
from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .. import gpu, store, timing, transcribe
from . import kit
from .plan import FORMAT_COMPONENT, Step

OPERATING_MODE = "Prototype Mode — worker session run by the Operator Console (the console acts as the Orchestration Layer; Kit F)"
CONTEXT_SEGMENTS = 2       # segments of context on each side of every source segment
TI_LINES_PER_PART = 60     # EP_0001 used 60-line parts

# The final JSON block each component must end with (gap K-01: give every component a fixed shape).
OUTPUT_SHAPES = {
    "IM": {"task_id": "TSK_xxxx", "episode": {}, "source_assets": [], "record_actions": [], "ids_used": []},
    "TI": {"task_id": "TSK_xxxx", "part": "n of N, or ASSEMBLY", "speakers": [], "transcript_versions": [], "transcript_segments": [],
           "conversation_map": None, "episode_change_request": None, "record_actions": [], "ids_used": []},
    "DISCOVERY": {"task_id": "TSK_xxxx", "topics": [], "stories": [], "insights": [], "claims": [], "sensitivity_flags": [], "quotes": [],
                  "quote_versions": [], "opportunities": [], "transcript_link_request": [], "record_actions": [], "ids_used": []},
    "CLAIM_SWEEP": {"task_id": "TSK_xxxx", "claims": [], "sensitivity_flags": [], "transcript_link_request": [], "record_actions": [], "ids_used": []},
    "VERIFY": {"task_id": "TSK_xxxx", "claims": [], "record_actions": [], "ids_used": []},
    "REEL": {"task_id": "TSK_xxxx", "reels": [], "cuts": [], "claims": [], "production_tasks": [], "opportunities": [],
             "opportunity_link_request": [], "record_actions": [], "ids_used": []},
    "CAROUSEL": {"task_id": "TSK_xxxx", "carousels": [], "slides": [], "claims": [], "opportunities": [],
                 "opportunity_link_request": [], "record_actions": [], "ids_used": []},
    "COMPILATION": {"task_id": "TSK_xxxx", "compilations": [], "cuts": [], "claims": [], "production_tasks": [], "opportunities": [],
                    "opportunity_link_request": [], "record_actions": [], "ids_used": []},
    "QUOTE": {"task_id": "TSK_xxxx", "quotes": [], "quote_versions": [], "claims": [], "opportunities": [], "transcript_link_request": [],
              "record_actions": [], "ids_used": []},
    "PRODUCTION": {"task_id": "TSK_xxxx", "production_tasks": [], "source_assets": [], "record_actions": [], "ids_used": []},
    "QC": {"task_id": "TSK_xxxx", "qc_records": [], "gate_results": [], "proposed_sensitivity_flags": [], "record_actions": [], "ids_used": []},
}

QC_BASE = ["STRUCTURAL_VALIDITY", "SOURCE_INTEGRITY", "QUOTE_INTEGRITY", "LANGUAGE_INTEGRITY", "CONTEXT_INTEGRITY",
           "CLAIM_REGISTRATION", "FACTUAL_ACCURACY", "SENSITIVITY_HANDLING", "OUTPUT_FORMAT_COMPLIANCE", "DUPLICATE_CONTENT"]
QC_EXTRA = {"REEL": ["NARRATIVE_COMPLETENESS", "SCORING_VALIDITY"], "CAROUSEL": ["NARRATIVE_COMPLETENESS", "SCORING_VALIDITY"],
            "COMPILATION": ["NARRATIVE_COMPLETENESS", "SCORING_VALIDITY"], "QUOTE_VERSION": ["SCORING_VALIDITY"]}
QC_PRE_PRODUCTION = ["TIMESTAMP_INTEGRITY", "PRODUCTION_FEASIBILITY", "APPROVAL_VALIDITY"]
MECHANICAL_GATES = ["TIMESTAMP_UNREADY", "APPROVAL_MISSING", "INTEGRITY_FLOOR"]


@dataclass
class Package:
    component: str
    kind: str
    task_type: str
    values: dict                     # starter label -> text (task ID and ID blocks filled after reservation)
    reserve: dict                    # prefix -> count
    attachments: dict = field(default_factory=dict)   # file name -> str | bytes | dict/list (JSON)
    turns: list = field(default_factory=list)          # later user turns in the same agent conversation
    shape: str = ""                  # OUTPUT_SHAPES key
    web_search: bool = False
    redact_preliminary: str | None = None   # format whose preliminary scores are hidden (blind scoring)
    expected: str = ""
    facts: list = field(default_factory=list)          # what the engine checked, for the dry-run report


# ---------------------------------------------------------------- helpers

def _segments_in_order(eid):
    trv_id = (eid.get("episode") or {}).get("current_transcript_version_id")
    trv = next((t for t in eid.get("transcript_versions") or [] if t["transcript_version_id"] == trv_id), None)
    by_id = {s["segment_id"]: s for s in eid.get("transcript_segments") or []}
    if not trv:
        return list(by_id.values())
    order = sorted(trv.get("segment_membership") or [], key=lambda m: m["order_index"])
    return [by_id[m["segment_id"]] for m in order if m["segment_id"] in by_id]


def _ms(ms):
    if ms is None:
        return "--"
    s, ms = divmod(int(ms), 1000)
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"


def compact_segments(eid) -> str:
    """Doc 11 §5.2 compact form, one line per segment, in transcript order."""
    out = []
    for s in _segments_in_order(eid):
        text = s.get("normalized_text") or s.get("original_text") or ""
        out.append(" | ".join([s["segment_id"], s.get("speaker_id") or "--", f"{_ms(s.get('start_ms'))}–{_ms(s.get('end_ms')) if s.get('end_ms') is not None else '--'}",
                               str(s.get("timestamp_status")), str(s.get("source_match_status")), text.replace("\n", " ")]))
    return "\n".join(out) + "\n"


def with_context(eid, seg_ids, n=CONTEXT_SEGMENTS):
    order = [s["segment_id"] for s in _segments_in_order(eid)]
    pos = {sid: i for i, sid in enumerate(order)}
    keep = set()
    for sid in seg_ids or []:
        if sid in pos:
            i = pos[sid]
            keep.update(order[max(0, i - n): i + n + 1])
    by_id = {s["segment_id"]: s for s in eid.get("transcript_segments") or []}
    return [by_id[s] for s in order if s in keep]


def _pick(eid, coll, idf, ids):
    ids = set(ids or [])
    return [r for r in eid.get(coll) or [] if r.get(idf) in ids]


def _one(eid, coll, idf, oid):
    return next((r for r in eid.get(coll) or [] if r.get(idf) == oid), None)


def _speakers_summary(eid):
    out = []
    for s in eid.get("speakers") or []:
        out.append(f"- {s['speaker_id']} {s.get('display_name') or '(no name)'}, {s.get('speaker_role')}, {s.get('identification_status')}")
    return "\n".join(out) or "NONE"


def _unattributed(eid):
    return [s["segment_id"] for s in _segments_in_order(eid) if s.get("segment_type") == "SPEECH" and not s.get("speaker_id")]


def _eid_ref(eid):
    return str(eid.get("eid_version"))


def _approval_ref(eid, oid, kind="EDITORIAL"):
    a = [x for x in eid.get("approvals") or [] if x.get("object_id") == oid and x.get("approval_type") == kind and x.get("approval_status") == "APPROVED"]
    return f"{a[-1]['approval_id']} ({kind}, APPROVED, {a[-1].get('actor') or 'editor'})" if a else "NONE"


def _prelim(opp, fmt):
    for f in opp.get("format_recommendations") or []:
        if f.get("format") == fmt and f.get("scoring_reference"):
            r = f["scoring_reference"]
            return f"{r.get('total_score')} (tier {r.get('selection_tier')}, {r.get('scoring_role')}, scored by Content Intelligence {r.get('scored_at') or ''})".strip()
    return "NONE"


def redact_scores(obj, fmt):
    """Blind scoring (DEF-002): remove every preliminary score for this format, wherever it appears."""
    obj = copy.deepcopy(obj)
    removed = []

    def walk(x, path):
        if isinstance(x, dict):
            if x.get("format") == fmt and "scoring_reference" in x:
                if x["scoring_reference"] is not None:
                    removed.append(path + ".scoring_reference")
                x["scoring_reference"] = "[withheld until your pass 2 score is recorded: blind scoring]"
            if x.get("scoring_model_id") == fmt and x.get("scoring_role") == "PRELIMINARY":
                for k in ("total_score", "selection_tier", "individual_criterion_scores"):
                    if k in x:
                        x[k] = "[withheld: blind scoring]"
                removed.append(path)
            for k, v in x.items():
                walk(v, f"{path}.{k}")
        elif isinstance(x, list):
            for i, v in enumerate(x):
                walk(v, f"{path}[{i}]")
    walk(obj, "$")
    return obj, removed


def records_extract(eid, opp=None, asset_ids=(), claim_ids=(), seg_ids=(), extra=None):
    """The task-scoped records file: everything the agent needs, with source segments in context."""
    seg_ids = set(seg_ids)
    claim_ids = set(claim_ids)
    flag_ids = set()
    rec = {"episode": eid.get("episode"), "speakers": eid.get("speakers") or []}
    if opp:
        rec["opportunity"] = opp
        seg_ids |= set(opp.get("source_segment_ids") or [])
        claim_ids |= set(opp.get("claim_ids") or [])
        flag_ids |= set(opp.get("sensitivity_flag_ids") or [])
        rec["topics"] = [t for t in eid.get("topics") or [] if set(t.get("related_segment_ids") or []) & seg_ids]
        rec["stories"] = _pick(eid, "stories", "story_id", opp.get("source_story_ids"))
        rec["insights"] = _pick(eid, "insights", "insight_id", opp.get("source_insight_ids"))
        rec["quotes"] = _pick(eid, "quotes", "quote_id", opp.get("source_quote_ids"))
        rec["quote_versions"] = [q for q in eid.get("quote_versions") or [] if q.get("quote_id") in set(opp.get("source_quote_ids") or [])]
    for coll, (idf, _, _) in {"reels": ("reel_id", 0, 0), "carousels": ("carousel_id", 0, 0), "compilations": ("compilation_id", 0, 0),
                              "quote_versions": ("quote_version_id", 0, 0)}.items():
        got = _pick(eid, coll, idf, asset_ids)
        if got:
            rec.setdefault(coll, [])
            rec[coll] += [g for g in got if g not in rec[coll]]
            for a in got:
                seg_ids |= set(a.get("source_segment_ids") or [])
                claim_ids |= set(a.get("claim_ids") or [])
                flag_ids |= set(a.get("sensitivity_flag_ids") or [])
                kids = set(a.get("cut_ids") or []) | set(a.get("slide_ids") or [])
                if kids:
                    rec.setdefault("cuts", []).extend(_pick(eid, "cuts", "cut_id", kids))
                    rec.setdefault("slides", []).extend(_pick(eid, "slides", "slide_id", kids))
                    for c in _pick(eid, "cuts", "cut_id", kids):
                        seg_ids |= set(c.get("source_segment_ids") or [])
    if asset_ids:
        ids = set(asset_ids)
        rec["approvals"] = [a for a in eid.get("approvals") or [] if a.get("object_id") in ids]
        rec["previous_qc_records"] = [q for q in eid.get("qc_records") or [] if q.get("object_id") in ids]
        rec["production_tasks"] = [p for p in eid.get("production_tasks") or [] if p.get("target_object_id") in ids]
    claims = _pick(eid, "factual_claims", "claim_id", claim_ids)
    for c in claims:
        seg_ids |= set(c.get("source_segment_ids") or [])
    rec["claims"] = claims
    rec["sensitivity_flags"] = _pick(eid, "sensitivity_flags", "flag_id", flag_ids)
    rec["source_segments_with_context"] = with_context(eid, seg_ids)
    if extra:
        rec.update(extra)
    return rec


# ---------------------------------------------------------------- builders

def build(ep: str, step: Step | dict, eid: dict | None = None) -> Package:
    step = step if isinstance(step, Step) else Step(**step)
    eid = eid or store.load_eid(ep)
    fn = {"IM": _im, "TI": _ti, "DISCOVERY": _discovery, "CLAIM_SWEEP": _sweep, "VERIFY": _verify,
          "DEVELOP": _develop, "REVISION": _develop, "QC": _qc,
          "PRODUCTION": _production}.get(step.kind)
    if not fn:
        raise ValueError(f"No package for {step.kind}: it is not an agent task.")
    return fn(ep, step, eid)


def _common(eid, ep):
    return {"COMPONENT": None, "OPERATING MODE": OPERATING_MODE, "EPISODE ID": ep, "CURRENT EID VERSION": _eid_ref(eid)}


def _im(ep, step, eid):
    d = store.episode_dir(ep)
    files, locs, status, tech = [], [], [], []
    atts = {}
    for i, f in enumerate(step.targets.get("files") or [], 1):
        sub, name = f.split("/", 1)
        p = d / sub / name
        imp = d / sub / f"{name}.import.json"
        meta = json.loads(imp.read_text(encoding="utf-8")) if imp.exists() else None
        kind = (meta or {}).get("kind_label") or ("transcript" if sub == "Original Transcript" else "media")
        files.append(f"{i}. {name} — {kind}" + (f" (imported from {meta['source_location']})" if meta else " (added to the folder directly)"))
        locs.append(f"{i}. Podcast Brain/Episode Workspaces/{ep}/{sub}/{name}")
        status.append(f"{i}. Present; {p.stat().st_size:,} bytes; sha256 {store.sha256(p)[:12]}…" if p.exists() else f"{i}. Not found")
        t = []
        if meta and meta.get("technical_metadata"):
            t.append(f"{name}: " + ", ".join(f"{k} {v}" for k, v in meta["technical_metadata"].items() if v is not None) + " (ffprobe)")
            atts[f"{name}.ffprobe.json"] = (d / sub / f"{name}.ffprobe.json").read_text(encoding="utf-8") if (d / sub / f"{name}.ffprobe.json").exists() else ""
        if sub == "Original Transcript" and p.exists():
            raw = p.read_bytes()
            try:
                text = raw.decode("utf-8-sig")
                t.append(f"{name}: text, UTF-8, {text.count(chr(10)) + (0 if text.endswith(chr(10)) else 1)} lines, {len(raw):,} bytes"
                         + ("; contains Devanagari" if re.search(r"[ऀ-ॿ]", text) else ""))
            except UnicodeDecodeError:
                t.append(f"{name}: {len(raw):,} bytes, not UTF-8 text")
            atts[name] = raw
        tech += t
    e = eid.get("episode") or {}
    v = {**_common(eid, ep), "COMPONENT": "Input Manager",
         "EPISODE": f"{ep} — the episode ID is already allocated and an episode record exists at object_version {e.get('object_version')}. Propose the episode record as an UPDATE based on that version.",
         "TASK": "Register the episode and its supplied source material: determine source_type, register each file below as a source asset, identify its format, and state input readiness for Transcript Intelligence.",
         "CURRENT EID VERSION": f"{ep}_eid_v{eid.get('eid_version'):04d}.json (eid_version {eid.get('eid_version')}), attached",
         "SOURCE FILES": "\n".join(files), "FILE LOCATIONS": "\n".join(locs), "FILE STATUS": "\n".join(status),
         "SUPPORTING METADATA": f"Episode title: {e.get('episode_title') or 'not supplied'}. Podcast: {e.get('podcast_name') or 'not supplied'}. Anything else not supplied.",
         "TECHNICAL METADATA": "\n".join(tech) or "None available.",
         "PROJECT CONFIGURATION": _project_config(ep)}
    n = len(step.targets.get("files") or [])
    return Package("Input Manager", "IM", "REGISTRATION", v, {"AST": max(5, 2 * n + 3)}, atts, [], "IM",
                   expected="Proposed episode record, proposed source asset records, input validation result, unresolved issues and handoff.",
                   facts=[f"{n} file(s) to register"] + tech)


def _project_config(ep):
    p = store.episode_dir(ep) / "Episode Intelligence Dossier" / "validator_config.json"
    cfg = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    lines = ["- Development selection mode: HUMAN_SHORTLIST."]
    if cfg.get("senior_reviewers"):
        lines.append(f"- Senior reviewers: {', '.join(cfg['senior_reviewers'])}.")
    lines.append(f"- Production approval required: {'yes' if cfg.get('production_approval_required') else 'no'}; publication approval required: {'yes' if cfg.get('publication_approval_required') else 'no'}.")
    return "\n".join(lines)


def _machine_note(ep, asset) -> str | None:
    """How the console's own Whisper transcription made this transcript, with the parts Whisper was unsure of."""
    loc = asset.get("file_location") or ""
    t = transcribe.transcription_note(ep, Path(loc).name) if loc else None
    if not t:
        return None
    unsure = "; ".join(f"{transcribe._ts(u['start'])}–{transcribe._ts(u['end'])}" for u in t.get("unsure_parts") or [])
    return (f"{Path(loc).name} was made by {t['engine']} ({t['model']}) on the editor's computer from {t['media_file']}, "
            f"told the speech is Hindi and to write English words in Devanagari. It is a machine transcript that no person "
            f"has checked, so every speaker label, name and English phrase is unverified; there are no speaker labels at all. "
            f"Each line is [start – end] text, timed against the source media. "
            + (f"Whisper was least sure of these parts: {unsure}. " if unsure else "")
            + f"{t.get('dropped_parts') or 0} part(s) Whisper marked as silence or repeated were left out. "
            "Treat it as Pathway A3 external transcription output.")


def _known_speakers(ep) -> str:
    """Supplied by the editor in the Operator Console: the host never changes, the guest is typed per episode."""
    from . import settings as cfg
    pp = cfg.people_for(ep)
    out = (f"Supplied by the editor: the host of every episode of this podcast is {pp['host']} (role HOST); "
           f"the host asks the questions.")
    if pp["guest"]:
        out += f" The guest of this episode is {pp['guest']} (role GUEST)."
    else:
        out += " The guest's name has not been supplied; any guest identification must come from the transcript, with its uncertainty recorded."
    return out + (" Use these names as display_name only once a speaker is matched to them from the transcript's content; "
                  "record the match and its basis in notes. The editor confirms identities at transcript acceptance.")


def _ti(ep, step, eid):
    sa = eid.get("source_assets") or []
    tr = [a for a in sa if "TRANSCRIPT" in str(a.get("asset_type"))]
    media = [a for a in sa if a not in tr]
    manifest, atts, lines_total = [], {}, 0
    for i, a in enumerate(sa, 1):
        loc = a.get("file_location") or ""
        p = store.library().parent / loc if loc else None
        present = bool(p and p.exists())
        manifest.append(f"{i}. SOURCE ASSET ID:\n   {a['asset_id']}\n\n   FILE NAME:\n   {a.get('file_name')}\n\n   FILE LOCATION:\n   {loc} (attached copy in this package)\n\n"
                        f"   FILE PRESENT:\n   {'YES' if present else 'NO'}\n\n   INPUT TYPE:\n   {'Transcript' if a in tr else 'Media'}\n")
        if present and a in tr:
            raw = p.read_bytes()
            atts[p.name] = raw
            lines_total = max(lines_total, raw.decode("utf-8", "replace").count("\n") + 1)
    machine = [n for n in (_machine_note(ep, a) for a in tr) if n]
    parts = max(1, -(-lines_total // TI_LINES_PER_PART))
    seg_per_part = TI_LINES_PER_PART * 2 - 10
    part_text = "SINGLE" if parts == 1 else ("All parts in this conversation, then ASSEMBLY. Split by line ranges; apply Section 15A rule 6 at every boundary.\n"
                                             + "; ".join(f"Part {k + 1} of {parts}: lines {k * TI_LINES_PER_PART + 1}–{min(lines_total, (k + 1) * TI_LINES_PER_PART)}" for k in range(parts)))
    e = eid.get("episode") or {}
    v = {**_common(eid, ep), "COMPONENT": "Transcript Intelligence",
         "CURRENT EID VERSION": f"{ep}_eid_v{eid.get('eid_version'):04d}.json (eid_version {eid.get('eid_version')}), attached",
         "CURRENT EPISODE OBJECT VERSION": str(e.get("object_version")), "INPUT MANIFEST": "\n".join(manifest),
         "EXISTING TRANSCRIPT VERSIONS": "NONE", "EXISTING SPEAKER RECORDS": _speakers_summary(eid),
         "EXISTING CONVERSATION MAP": "NONE",
         "TRANSCRIPTION METHOD": "Other approved service: " + " ".join(machine) if machine else "Supplied transcript",
         "SOURCE MEDIA AVAILABLE": "YES" if media else "NO", "OPERATOR MEDIA CHECKS": "NONE",
         "PART": part_text, "EXTERNAL PROCESSING OUTPUT": "NONE",
         "OPERATOR-SUPPLIED TECHNICAL METADATA": "See the source asset records in the attached EID (their notes hold the technical metadata).",
         "KNOWN SPEAKER INFORMATION": _known_speakers(ep),
         "KNOWN LANGUAGE INFORMATION": e.get("original_language") or "None supplied (detect; do not assume).",
         "EXISTING EID RECORDS": f"{ep}_eid_v{eid.get('eid_version'):04d}.json attached"}
    turns = [f"Continue with Part {k + 1} of {parts}." for k in range(1, parts)] + (["Now do the ASSEMBLY."] if parts > 1 else [])
    return Package("Transcript Intelligence", "TI", "TRANSCRIPT", v,
                   {"SPK": 10, "TRV": 2, "SEG": seg_per_part * parts, "MAP": 1, "MSC": 40}, atts, turns, "TI",
                   expected="Speaker records, transcript version, segments, conversation map, reliability assessment, episode change request, JSON.",
                   facts=[f"Transcript: {lines_total} lines, {parts} part(s) of {TI_LINES_PER_PART} lines"])


def _discovery(ep, step, eid):
    segs = _segments_in_order(eid)
    trv = _one(eid, "transcript_versions", "transcript_version_id", (eid.get("episode") or {}).get("current_transcript_version_id")) or {}
    cmap = eid.get("conversation_map") or {}
    un = _unattributed(eid)
    v = {**_common(eid, ep), "COMPONENT": "Content Intelligence", "TASK TYPE": "DISCOVERY",
         "STEP": "1, 2, 3 (batches until none remain), 4 ASSEMBLY (Section 24A). Do each step in turn; each step is its own message in this conversation."
                 if len(segs) > 150 else "SINGLE",
         "CURRENT EPISODE OBJECT VERSION": str((eid.get("episode") or {}).get("object_version")),
         "CURRENT TRANSCRIPT VERSION ID": trv.get("transcript_version_id", "NONE"),
         "TRANSCRIPT VERSION STATUS": str(trv.get("version_status")), "TRANSCRIPT PROCESSING STATUS": str(trv.get("transcript_processing_status")),
         "TRANSCRIPT ALIGNMENT STATUS": str(trv.get("alignment_status")),
         "CONVERSATION MAP ID": f"{cmap.get('conversation_map_id')} (object_version {cmap.get('object_version')})" if cmap else "NONE",
         "SOURCE ASSET IDS": ", ".join(a["asset_id"] for a in eid.get("source_assets") or []),
         "SPEAKER RECORDS": f"Attached: {ep}_speakers.json\n{_speakers_summary(eid)}",
         "TRANSCRIPT SEGMENTS": f"Attached: {ep}_segments_compact.txt (Section 5.2 compact form, {len(segs)} lines, in transcript order). Full records are in the EID snapshot.",
         "CONVERSATION MAP": f"Attached: {ep}_conversation_map.json" if cmap else "NONE",
         "TOPICS": "NONE", "STORIES": "NONE", "INSIGHTS": "NONE", "SPEAKER CLAIMS": "NONE", "SENSITIVITY FLAGS": "NONE",
         "OPPORTUNITIES": "NONE", "QUOTES": "NONE", "DEVELOPMENT SELECTION MODE": "HUMAN_SHORTLIST",
         "AUTO_THRESHOLD CONFIGURATION": "Not applicable",
         "EDITORIAL CONFIGURATION": _reel_playbook("discovery") + "\n\nNo other brand, audience or platform configuration has been approved. "
                                    "Apply the Document 03 defaults for everything the playbook doesn't cover and do not invent brand settings.",
         "QTV": "NONE (discovery creates no quote versions, Section 17.8)",
         "ADDITIONAL RESERVED IDS": "NONE. Activity entries are written by the operator at synchronisation.",
         "ACCEPTED QUOTE RECOMMENDATIONS (QUOTE_DEVELOPMENT only)": "Not applicable",
         "OPERATOR INSTRUCTIONS": _facts_block(eid, un) + _idea_limit(ep) + NO_SINGLE_COMPILATIONS}
    atts = {f"{ep}_segments_compact.txt": compact_segments(eid), f"{ep}_speakers.json": eid.get("speakers") or []}
    if cmap:
        atts[f"{ep}_conversation_map.json"] = cmap
    k = max(1.0, len(segs) / 340)
    res = {p: int(n * k) for p, n in {"TOP": 30, "STO": 30, "INS": 40, "CLM": 80, "SFL": 30, "OPP": 40, "QTE": 60}.items()}
    turns = ["Now do Step 2.", "Now do Step 3, batch 1.", "<continue Step 3 with the next batch until none remain>", "Now do Step 4 ASSEMBLY."] if len(segs) > 150 else []
    return Package("Content Intelligence", "DISCOVERY", "DISCOVERY", v, res, atts, turns, "DISCOVERY",
                   facts=[f"{len(segs)} segments", f"{len(un)} speech segments without a speaker"])


def _guest_claims(ep, eid) -> str:
    """The editor's rule (Settings → Fact-checking): the guest's words are the guest's own view, not fact-checked."""
    from . import settings as cfg
    if cfg.load().get("fact_check") == "off":
        return ("Editor's instruction (set in the Operator Console): fact-checking is switched off for this show. Claims are not "
                "fact-checked and stay NOT_CHECKED by the editor's decision; where the editor has signed one off with a "
                "FACTUAL_VERIFICATION approval saying it is used as said in the episode, that is the person's decision Doc 05 §5A.2 "
                "asks for, so treat it as resolved. Still check that everything the show writes itself (captions, on-screen text, "
                "titles, slide lines) matches what was actually said in the episode: names, numbers and quotes exactly as spoken. "
                "Present a speaker's claims as their words, not as facts in the show's voice. ")
    if cfg.load().get("fact_check") != "not_guest":
        return ""
    host = cfg.people_for(ep)["host"]
    guests = [s.get("display_name") for s in eid.get("speakers") or []
              if s.get("identification_status") == "IDENTIFIED" and s.get("display_name") != host]
    if not guests:
        return ""
    return (f" Editor's instruction (set in the Operator Console): claims spoken by the guest ({', '.join(guests)}) are the guest's "
            "own views and are not fact-checked; they stay NOT_CHECKED by the editor's decision. Present them as the guest's words, "
            f"attributed to the guest, never as statements of fact in the voice of the show or of {host}. Claims {host} makes are "
            "checked as usual. Where the editor has signed off a guest's claim with a FACTUAL_VERIFICATION approval saying it is used as "
            "the guest's own words, that is the person's decision Doc 05 §5A.2 asks for: treat the claim as resolved for an ATTRIBUTED use. ")


def _reel_playbook(stage: str) -> str:
    """The show's reel playbook and the editor's past reel decisions (app/playbook.py; Shashank, 2026-12-11)."""
    from .. import playbook
    return playbook.for_claude(stage)


NO_SINGLE_COMPILATIONS = ("\n\nEditor's instruction (standing, 2026-12-11): do not recommend the COMPILATION format for any "
                          "opportunity. Compilations are made only across episodes, by the console, from several episodes' "
                          "transcripts; a compilation from this one episode is not wanted.")


def _idea_limit(ep) -> str:
    """The editor's own limit from the console's settings, passed on as the editor's instruction."""
    from . import settings
    n = settings.pieces_for(ep)["ideas"]
    if not n:
        return ""
    return (f"\n\nEditor's instruction (set for this episode in the Operator Console): register at most {n} content "
            f"opportunities, the strongest {n}. Register fewer if fewer qualify; never invent one to reach {n}.")


def _facts_block(eid, un):
    segs = _segments_in_order(eid)
    other = sum(1 for s in segs if s.get("segment_type") == "OTHER")
    ns = sum(1 for s in segs if s.get("segment_type") == "NON_SPEECH")
    untimed = sum(1 for s in segs if s.get("start_ms") is None)
    lines = ["Facts computed from the dossier (not instructions to reach any conclusion):"]
    if un:
        lines.append(f"- {len(un)} speech segments have speaker_id null: {', '.join(un)}. Do not attribute them, register claims from them or quote them (Section 5.2).")
    if other or ns:
        lines.append(f"- {other} segments are type OTHER and {ns} are NON_SPEECH; they are not speech.")
    if untimed:
        lines.append(f"- {untimed} segments (of all types) have no start time.")
    media = [a for a in eid.get("source_assets") or [] if "TRANSCRIPT" not in str(a.get("asset_type"))]
    if not media:
        lines.append("- No audio or video is registered. Production readiness is out of scope; note TIMESTAMP_UNREADY consequences under weaknesses where relevant.")
    return "\n".join(lines)


def _sweep(ep, step, eid):
    oid = step.targets["opportunity_id"]
    o = _one(eid, "content_opportunities", "opportunity_id", oid)
    segs = with_context(eid, o.get("source_segment_ids"), 0)
    v = {**_common(eid, ep), "COMPONENT": "Content Intelligence",
         "TASK TYPE": f"DISCOVERY — CLAIM_SWEEP for {oid}: register every checkable speaker claim in the segments listed below that is not registered yet. "
                      "No new topics, stories, insights, quotes or opportunities (gap K-02: the kit has no registration-only task type).",
         "STEP": "SINGLE",
         "CURRENT EPISODE OBJECT VERSION": str((eid.get("episode") or {}).get("object_version")),
         "CURRENT TRANSCRIPT VERSION ID": str((eid.get("episode") or {}).get("current_transcript_version_id")),
         "TRANSCRIPT SEGMENTS": f"In scope ({len(segs)}): {', '.join(s['segment_id'] for s in segs)}. Records with context: {ep}_{oid}_sweep_records.json",
         "SPEAKER CLAIMS": f"Existing claims on these segments are in the records file ({len(o.get('claim_ids') or [])} linked to {oid}).",
         "DEVELOPMENT SELECTION MODE": "HUMAN_SHORTLIST", "AUTO_THRESHOLD CONFIGURATION": "Not applicable",
         "ADDITIONAL RESERVED IDS": "NONE", "ACCEPTED QUOTE RECOMMENDATIONS (QUOTE_DEVELOPMENT only)": "Not applicable",
         "TOP": "NONE", "STO": "NONE", "INS": "NONE", "OPP": "NONE", "QTE": "NONE", "QTV": "NONE",
         "OPERATOR INSTRUCTIONS": "Why: DEF-007 — discovery once missed 13 checkable claims in segments a reel later used. Register only claims; leave everything else unchanged."}
    for lab in ("TRANSCRIPT VERSION STATUS", "TRANSCRIPT PROCESSING STATUS", "TRANSCRIPT ALIGNMENT STATUS", "CONVERSATION MAP ID", "SOURCE ASSET IDS",
                "SPEAKER RECORDS", "CONVERSATION MAP", "TOPICS", "STORIES", "INSIGHTS", "SENSITIVITY FLAGS", "OPPORTUNITIES", "QUOTES",
                "EDITORIAL CONFIGURATION"):
        v.setdefault(lab, "See the records file and the EID snapshot.")
    rec = records_extract(eid, opp=o)
    return Package("Content Intelligence", "CLAIM_SWEEP", "CLAIM_SWEEP", v, {"CLM": 40, "SFL": 10},
                   {f"{ep}_{oid}_sweep_records.json": rec}, [], "CLAIM_SWEEP", facts=[f"{len(segs)} segments in scope"])


def _verify(ep, step, eid):
    ids = step.targets["claim_ids"]
    claims = _pick(eid, "factual_claims", "claim_id", ids)
    lines = [f"{c['claim_id']} at object_version {c.get('object_version')} — {c.get('claim_text')} [{c.get('claim_type')}, {c.get('claim_origin')}, "
             f"{c.get('speaker_id') or c.get('introduced_in_object_id')}]" for c in claims]
    uses = []
    for coll in ("reels", "carousels", "compilations", "quote_versions"):
        for a in eid.get(coll) or []:
            for p in a.get("claim_presentations") or []:
                if p.get("claim_id") in ids:
                    aid = a.get("reel_id") or a.get("carousel_id") or a.get("compilation_id") or a.get("quote_version_id")
                    uses.append(f"{aid} v{a.get('object_version')}: {p['claim_id']} {p.get('presentation_mode')}, {p.get('location')}, context_added {p.get('context_added')}")
    v = {**_common(eid, ep), "COMPONENT": "Claim Verification Function", "CLAIMS TO VERIFY": "\n".join(lines),
         "DISPATCH REASON (Document 05 §4.0)": step.targets.get("dispatch_reason", ""),
         "ASSET USE OF EACH CLAIM": "\n".join(uses) or "Not used by an asset yet",
         "SOURCE CONTEXT": f"Attached: {ep}_verification_records.json (claims and their source segments with context)",
         "RESERVED IDS": None, "RESEARCH TOOLS AVAILABLE IN THIS CONVERSATION": "Web search ON",
         "OPERATOR INSTRUCTIONS": "NONE"}
    rec = records_extract(eid, claim_ids=ids)
    return Package("Verification Function", "VERIFY", "VERIFICATION", v, {"CLM": max(4, 2 * len(ids))},
                   {f"{ep}_verification_records.json": rec}, [], "VERIFY", web_search=True, facts=[f"{len(ids)} claim(s)"])


def _develop(ep, step, eid):
    t = step.targets
    revision = step.kind == "REVISION"
    if revision:
        aid = t["object_id"]
        coll = {"REEL": "reels", "CAROUSEL": "carousels", "COMPILATION": "compilations", "QUOTE_VERSION": "quote_versions"}[t["object_type"]]
        idf = {"reels": "reel_id", "carousels": "carousel_id", "compilations": "compilation_id", "quote_versions": "quote_version_id"}[coll]
        asset = _one(eid, coll, idf, aid)
        fmt = {"QUOTE_VERSION": "QUOTE"}.get(t["object_type"], t["object_type"])
        o = _one(eid, "content_opportunities", "opportunity_id", asset.get("opportunity_id")) if asset.get("opportunity_id") else None
        if o is None and fmt == "QUOTE":
            o = next((x for x in eid.get("content_opportunities") or [] if asset.get("quote_id") in (x.get("source_quote_ids") or [])), None)
    else:
        fmt, asset, aid = t["format"], None, None
        o = _one(eid, "content_opportunities", "opportunity_id", t["opportunity_id"])
    comp, ttype, _, _ = FORMAT_COMPONENT[fmt]
    oid = o["opportunity_id"] if o else None
    label = {"REEL": "REEL", "CAROUSEL": "CAROUSEL", "COMPILATION": "COMPILATION"}.get(fmt)
    rec = records_extract(eid, opp=o, asset_ids=[aid] if aid else [])
    qc_note = ""
    if revision:
        qc = [q for q in eid.get("qc_records") or [] if q.get("object_id") == aid and q.get("qc_evaluation_id") == t.get("qc_evaluation_id")]
        rec["qc_records_to_address"] = qc
        if fmt in ("REEL", "COMPILATION") and asset:
            from .. import reel_prep
            wt = {c: json.loads(f.read_text(encoding="utf-8")) for c in asset.get("cut_ids") or []
                  if (f := reel_prep._cache(ep) / f"{c}.json").exists()}
            if wt:  # each word's time in the episode, read from the audio, for exact cut and trim points
                rec["word_times"] = wt
        qc_note = (f"Revise {aid} (now v{asset.get('object_version')}) to make the changes the editor asked for, in the editor's own words: "
                   f"«{t['change_request']}». Change only what this asks for and keep every other field as it is. "
                   if t.get("change_request") else
                   f"Revise {aid} (now v{asset.get('object_version')}) to address QC evaluation {t.get('qc_evaluation_id')} ({len(qc)} records in the records file). ")
    redact = None
    if fmt == "COMPILATION":
        rec, removed = redact_scores(rec, "COMPILATION")
        redact = "COMPILATION"
    att_name = f"{ep}_{('REV_' + aid) if revision else oid}_records.json"
    v = {**_common(eid, ep), "COMPONENT": comp, "TASK TYPE": "REVISION" if revision else ttype}
    if fmt == "QUOTE":
        v.update({"TASK TYPE": "QUOTE_DEVELOPMENT" + (" — revision of an existing quote version after QC" if revision else ""), "STEP": "SINGLE",
                  "CURRENT EPISODE OBJECT VERSION": str((eid.get("episode") or {}).get("object_version")),
                  "CURRENT TRANSCRIPT VERSION ID": str((eid.get("episode") or {}).get("current_transcript_version_id")),
                  "ACCEPTED QUOTE RECOMMENDATIONS (QUOTE_DEVELOPMENT only)": f"{oid}: {_approval_ref(eid, oid)}",
                  "DEVELOPMENT SELECTION MODE": "HUMAN_SHORTLIST", "AUTO_THRESHOLD CONFIGURATION": "Not applicable",
                  "TOP": "NONE", "STO": "NONE", "INS": "NONE", "OPP": "NONE", "SFL": "NONE", "ADDITIONAL RESERVED IDS": "NONE",
                  "OPERATOR INSTRUCTIONS": qc_note + _guest_claims(ep, eid) + f"Records: {att_name}."})
        for lab in ("TRANSCRIPT VERSION STATUS", "TRANSCRIPT PROCESSING STATUS", "TRANSCRIPT ALIGNMENT STATUS", "CONVERSATION MAP ID", "SOURCE ASSET IDS",
                    "SPEAKER RECORDS", "TRANSCRIPT SEGMENTS", "CONVERSATION MAP", "TOPICS", "STORIES", "INSIGHTS", "SPEAKER CLAIMS",
                    "SENSITIVITY FLAGS", "OPPORTUNITIES", "QUOTES", "EDITORIAL CONFIGURATION"):
            v.setdefault(lab, f"In {att_name} and the EID snapshot.")
        return Package(comp, "QUOTE", "QUOTE_DEVELOPMENT", v, {"QTV": 10, "CLM": 10} if not revision else {"CLM": 10},
                       {att_name: rec}, [], "QUOTE", facts=[f"Idea {oid}"])
    prelim = _prelim(o, fmt) if o else "NONE"
    v.update({"PASS": "1 DEVELOPMENT, then 2 SCORING AND RECORDS, as two messages in this conversation",
              "OPPORTUNITY ID": str(oid), "OPPORTUNITY OBJECT VERSION": str(o.get("object_version")) if o else "NONE",
              "SELECTION REFERENCE": _approval_ref(eid, oid) if oid else "NONE",
              f"PRELIMINARY {label} SCORE": ("Withheld until your pass 2 score is recorded (blind scoring, DEF-002); it is sent in a later message."
                                             if fmt == "COMPILATION" else prelim),
              f"{label} ID": aid or "the first ID in the reserved block",
              f"CURRENT {label} OBJECT VERSION": str(asset.get("object_version")) if asset else "NONE",
              "CURRENT TRANSCRIPT VERSION ID": str((eid.get("episode") or {}).get("current_transcript_version_id")),
              "SOURCE ASSET IDS": ", ".join(a["asset_id"] for a in eid.get("source_assets") or []),
              "OPERATOR CONFIGURATION": _operator_config(fmt) + ("\nCreative direction for choosing and cutting the moment: the show's reel "
                                                                 "playbook, given in full under OPERATOR INSTRUCTIONS." if fmt == "REEL" else ""),
              "ADDITIONAL IDS": "NONE",
              "OPERATOR INSTRUCTIONS": qc_note + _guest_claims(ep, eid) + "Run pass 1, then pass 2, in this one conversation. " + _facts_block(eid, _unattributed(eid))
                                       + ("\n\n" + _reel_playbook("reel") if fmt == "REEL" else "")})
    for lab in kit.labels(kit.starter_path(comp).read_text(encoding="utf-8")):
        if lab in ("SOURCE SEGMENTS", "SPEAKER RECORDS", "OPPORTUNITY RECORD", "RELATED TOPICS", "RELATED STORIES", "RELATED INSIGHTS",
                   "QUOTE VERSIONS", "CLAIM RECORDS", "SENSITIVITY FLAGS", "RELATED TOPICS, STORIES AND INSIGHTS", "CONVERSATION MAP"):
            v[lab] = f"In {att_name} (segments include surrounding context). Full EID snapshot attached for anything else."
        if lab.startswith("EXISTING ") and lab.endswith("(REVISION)"):
            v[lab] = f"In {att_name}" if revision else "NONE"
    res = {"REEL": {"REL": 1, "CUT": 15, "CLM": 10, "PRD": 3, "OPP": 3}, "CAROUSEL": {"CAR": 1, "SLD": 15, "CLM": 10, "OPP": 3},
           "COMPILATION": {"CMP": 1, "CUT": 30, "CLM": 10, "PRD": 3, "OPP": 3}}[fmt]
    if revision:
        res = {k: n for k, n in res.items() if k not in ("REL", "CAR", "CMP")}
    turns = ["Now do pass 2: SCORING AND RECORDS."]
    if fmt == "COMPILATION":
        turns.append(f"Your pass 2 score is recorded. The preliminary score was {prelim}. Report the gap as Document 14 requires; do not change your score.")
    return Package(comp, fmt, "REVISION" if revision else ttype, v, res, {att_name: rec}, turns, fmt,
                   redact_preliminary=redact, facts=[f"Idea {oid}", f"Format {fmt}"] + ([f"Revision of {aid}"] if revision else []))


def _qc(ep, step, eid):
    t = step.targets
    aid, otype, ver, stage = t["object_id"], t["object_type"], t["object_version"], t["stage"]
    coll = {"REEL": "reels", "CAROUSEL": "carousels", "COMPILATION": "compilations", "QUOTE_VERSION": "quote_versions"}[otype]
    idf = {"reels": "reel_id", "carousels": "carousel_id", "compilations": "compilation_id", "quote_versions": "quote_version_id"}[coll]
    asset = _one(eid, coll, idf, aid)
    # Doc 06 §4A.2: the check before cutting and the check of the cut video are their own checks, not the editorial ones
    checks = QC_PRE_PRODUCTION if stage == "PRE_PRODUCTION" else QC_BASE + QC_EXTRA.get(otype, [])
    quick = ""
    if stage == "PRE_PRODUCTION":
        from .. import approved
        text = approved.light_change(ep, eid, aid)
        if approved.carried_qc(ep, eid, aid) is not None and text is not None:
            # Shashank's rule (2026-12-10): a format or timing change gets this quick technical check, not a full one
            if text:
                checks = checks + ["QUOTE_INTEGRITY", "LANGUAGE_INTEGRITY"]
            quick = (f"This version changed only format, timing or small text from v{ver - 1}, whose full evaluation "
                     f"({approved.carried_qc(ep, eid, aid).get('qc_evaluation_id')}) passed and stands, by the editor's rule. "
                     + (f"Check that the changed text fields ({', '.join(text)}) match what was said in the episode. " if text else "")
                     + "Do not repeat the editorial checks. ")
    gates = {g.get("gate_code"): g for g in asset.get("gate_results") or []}
    mech = "\n".join(f"{g}: {gates[g].get('result')} — {gates[g].get('evidence')}" if g in gates else f"{g}: not computed for this version"
                     for g in MECHANICAL_GATES)
    o = _one(eid, "content_opportunities", "opportunity_id", asset.get("opportunity_id")) if asset.get("opportunity_id") else None
    rec = records_extract(eid, opp=o, asset_ids=[aid])
    name = f"{ep}_QC_{aid}_v{ver}_records.json"
    v = {**_common(eid, ep), "COMPONENT": "Quality Control", "CURRENT EID VERSION": f"{eid.get('eid_version')} (sha256 in TRANSFER_MANIFEST.json)",
         "EVALUATION TARGET": f"{aid} at object_version {ver}, type {otype}", "EVALUATION STAGE": stage,
         "QC EVALUATION ID": f"QCE-{aid}-v{ver}-{stage}",
         "REQUIRED CHECKS (Document 06 §4A.2)": ", ".join(checks) + " — one QC record per check, plus one EVALUATION_SUMMARY record",
         "MECHANICAL GATES (computed by the operator with the validator, for review only — Document 06 §5.5)": mech,
         "RECORDS SUPPLIED": f"{name}: the asset, its children, the accepted opportunity, source segments with context, speakers, claims with "
                             "verification fields, sensitivity flags, approvals and previous QC records. Full EID snapshot attached.",
         "POST_PRODUCTION EVIDENCE (POST_PRODUCTION only)": _post_evidence(ep, eid, t) if stage == "POST_PRODUCTION" else "Not applicable",
         "OPERATOR INSTRUCTIONS": quick + "You see only the records, never the developing agent's conversation (QC independence). "
                                  "Do not change editorial records, verification statuses, dispositions or approvals. Propose QC records only."
                                  + (_guest_claims(ep, eid) + "A guest claim that is NOT_CHECKED for this reason is not a QC failure by "
                                     "itself when the piece attributes it to the guest." if _guest_claims(ep, eid) else "")
                                  + ("\n\n" + _reel_playbook("qc") if otype == "REEL" and stage not in ("PRE_PRODUCTION", "POST_PRODUCTION") else "")}
    return Package("Quality Control", "QC", f"QC_{stage}", v, {"QC": len(checks) + 2}, {name: rec}, [], "QC",
                   facts=[f"{len(checks)} required checks", f"Stage {stage}"])


EVIDENCE_TURN = "<production-evidence>"


def production_paths(ep: str, pid: str) -> dict:
    d = store.episode_dir(ep)
    return {"source": d / "Source Media", "work": d / "Final Deliverables" / pid / "work", "output": d / "Final Deliverables" / pid}


def _post_evidence(ep, eid, t):
    pid = t.get("production_task_id")
    prd = next((x for x in eid.get("production_tasks") or [] if x.get("production_task_id") == pid), None)
    if not prd:
        return "No production task found for this evaluation."
    outs = _pick(eid, "source_assets", "asset_id", prd.get("output_asset_ids"))
    ev = production_paths(ep, pid)["work"] / "evidence.md"
    return (f"Production task {pid} (status {prd.get('production_status')}); outputs: "
            + "; ".join(f"{a['asset_id']} {a.get('file_location')}" for a in outs)
            + f". Execution log and evidence: {ev.relative_to(store.episode_dir(ep)) if ev.exists() else 'not found'} (attached).")


def _last_failure(paths: dict) -> str:
    """An earlier attempt at this cut stopped before making a video: show Claude how, so the new script avoids it."""
    log = Path(paths["work"]) / "execution_log.txt"
    if not log.exists():
        return ""
    text = log.read_text(encoding="utf-8", errors="replace")
    if "with exit code 0 ===" in text.split("=== validate.sh")[0]:
        return ""
    tail = "\n".join(text.split("=== validate.sh")[0].splitlines()[-25:])
    return ("\n\nAN EARLIER ATTEMPT AT THIS CUT STOPPED BEFORE MAKING A VIDEO. The end of its execution log:\n```\n" + tail +
            "\n```\nFind the cause and write a script that avoids it. Check what the tools in EXECUTION ENVIRONMENT really "
            "support before deciding something is missing.")


def _operator_config(fmt: str) -> str:
    """The show's standard format goes in from the start, so a piece isn't stopped before cutting for lacking one
    (Dean, 2026-12-10/11: every reel and the compilation were). Shashank's rule: fix it for every future episode."""
    from . import settings as cfg
    f = cfg.load().get({"REEL": "reel_format", "COMPILATION": "compilation_format"}.get(fmt, "")) or {}
    ar = f.get("aspect_ratio") or "NONE"
    if fmt == "REEL":
        from .. import reel_style
        if reel_style.on():   # the console makes the vertical frame itself (see THE SHOW'S EDITING STYLE below)
            f = {**f, "layout": "the script makes a full-frame 16:9 cut; the console turns it into the 1080x1920 reel "
                                "(speaker crop, push-ins, opener, end card), see the instructions"}
    ex = (f"resolution {f['resolution']}, frame rate {f['frame_rate']}, file format {f['file_format']}, layout: {f['layout']}, "
          f"subtitle style: {f['subtitle_style']}" + (f", music: {f['music']}" if f.get("music") else "")) if f else "NONE"
    return ("Target duration: NONE\nTarget platform: NONE\nTarget audience: NONE\nLanguage preference: episode default\n"
            f"Brand or speaker voice: NONE\nCreative direction: NONE\nAspect ratio: {ar}\nExport settings: {ex}")


def _finish_instructions(kind: str | None, work) -> str:
    """What the console does after the script: a reel gets the show's editing style when it is on (music, captions and
    the vertical frame included); otherwise music and captions as before."""
    from .. import captions, reel_style
    from .. import music as music_mod
    if kind == "REEL" and reel_style.on():
        return captions.instructions() + reel_style.instructions(work)
    return (music_mod.instructions() if kind in ("REEL", "COMPILATION") else "") + captions.instructions()


def _production(ep, step, eid):
    from .. import captions
    from .. import music as music_mod
    import platform
    import shutil
    import subprocess
    t = step.targets
    pid = t["production_task_id"]
    prd = _one(eid, "production_tasks", "production_task_id", pid)
    coll = {"REEL": "reels", "COMPILATION": "compilations", "DISTRIBUTION_ASSET": "distribution_assets"}[prd["target_object_type"]]
    idf = {"reels": "reel_id", "compilations": "compilation_id", "distribution_assets": "distribution_asset_id"}[coll]
    target = _one(eid, coll, idf, prd["target_object_id"])
    rec = records_extract(eid, asset_ids=[prd["target_object_id"]])
    rec["production_task"] = prd
    rec["cuts"] = _pick(eid, "cuts", "cut_id", prd.get("cut_ids"))
    rec["source_assets"] = _pick(eid, "source_assets", "asset_id", prd.get("source_asset_ids")) or [
        a for a in eid.get("source_assets") or [] if a.get("asset_type") in ("MASTER_VIDEO", "MASTER_AUDIO", "CAMERA_ANGLE")]
    seg = set(prd.get("source_segment_ids") or [])
    for c in rec["cuts"]:
        seg |= set(c.get("source_segment_ids") or [])
    rec["source_segments_with_context"] = with_context(eid, seg)
    # Where each cut sits in the episode, read from the cut record or its segments (an end marked
    # end_is_a_guess is the next segment's start, because the captions carry start times only).
    spans = timing.timings(eid)
    rec["cut_times"] = [{"cut_id": c["cut_id"], "times": [
        {"start_ms": r["start_ms"], "end_ms": r["end_ms"], "end_is_a_guess": r["end_guessed"], "text": timing.range_text(r)}
        for r in spans[c["cut_id"]]["ranges"]], "segments_without_time": spans[c["cut_id"]]["untimed_segment_ids"]}
        for c in rec["cuts"]]
    if prd["target_object_type"] in ("REEL", "COMPILATION") and target:
        # Each word's time in the episode, read from the audio (Whisper on this computer), so the script can cut at the
        # exact words. Before, only reels that a check had stopped got them: Ritu's REL_0005 passed its check, so its
        # script asked for trim points by hand and then tried to download a speech model itself (2026-12-15).
        from .. import reel_prep
        try:
            reel_prep.word_times(ep, eid, target)
        except Exception:  # noqa: BLE001 - without them the script still has the segment times
            pass
        wt = {c: json.loads(f.read_text(encoding="utf-8")) for c in prd.get("cut_ids") or target.get("cut_ids") or []
              if (f := reel_prep._cache(ep) / f"{c}.json").exists()}
        if wt:
            rec["word_times"] = wt
    probes = {}
    d = store.episode_dir(ep)
    for a in rec["source_assets"]:
        f = d / (a.get("file_location") or "").split(f"{ep}/", 1)[-1]
        pr = f.parent / (f.name + ".ffprobe.json")
        if pr.exists():
            probes[a["asset_id"]] = json.loads(pr.read_text(encoding="utf-8") or "null")
    rec["ffprobe"] = probes
    pre = [q for q in eid.get("qc_records") or [] if q.get("object_id") == prd["target_object_id"] and q.get("evaluation_stage") == "PRE_PRODUCTION"
           and q.get("qc_type") == "EVALUATION_SUMMARY" and q.get("object_version") == target.get("object_version")]
    paths = production_paths(ep, pid)

    def ver(cmd):
        exe = shutil.which(cmd)
        if not exe:
            return f"{cmd}: not installed"
        try:
            return subprocess.run([exe, "-version"], capture_output=True, text=True, timeout=10).stdout.splitlines()[0]
        except Exception:
            return f"{cmd}: installed, version unknown"
    name = f"{ep}_{pid}_records.json"
    v = {**_common(eid, ep), "COMPONENT": "Production Engine", "PASS": "1 VALIDATE AND PREPARE (pass 2 follows in this conversation once the script has run)",
         "PRODUCTION TASK": f"In {name} (production_task).",
         "PRODUCTION TASK STATUS AND VERSION": f"{prd.get('production_status')}, object_version {prd.get('object_version')}",
         "TARGET ASSET": f"{prd['target_object_id']} ({prd['target_object_type']}), target_object_version {prd.get('target_object_version')}, "
                         f"current version {target.get('object_version')}",
         "TARGET ASSET RECORD": f"In {name} ({coll}).",
         "CUT RECORDS AND SEGMENTS": f"In {name} (cuts, source_segments_with_context; start and end of each cut in the episode under cut_times).",
         "SOURCE ASSETS": f"In {name} (source_assets, and ffprobe output under ffprobe)." + ("" if probes else " No ffprobe output was found for the media."),
         "APPROVALS": f"In {name} (approvals).",
         "PRE_PRODUCTION QC": "; ".join(f"{q.get('qc_evaluation_id')}: {q.get('qc_outcome')}" for q in pre) or "NONE",
         "BRAND ASSETS AND CONFIGURATION": "NONE",
         "EXECUTION ENVIRONMENT": f"Operating system: {platform.system()} {platform.release()}\nTools and versions (ffmpeg, ffprobe, other): "
                                  f"{ver('ffmpeg')}; {ver('ffprobe')}; bash"
                                  + (f"; NVIDIA graphics card encoding works: write H.264 with {' '.join(gpu.h264('medium', 18))} "
                                     "instead of libx264" if gpu.video() else "") + "\n"
                                  f"Workspace paths (source, working, output): {paths['source']}, "
                                  f"{paths['work']}, {paths['output']}\nAutomated tracking available: NO",
         "CROP COORDINATES (if reframing and not in instructions)": "NONE",
         "PASS 2 EVIDENCE (pass 2 only)": "Not yet: sent after the script runs.",
         "OPERATOR INSTRUCTIONS": "Put the execution script in one ```bash block whose first line is '# EXECUTION SCRIPT', the validation script in "
                                  "one ```bash block whose first line is '# VALIDATION SCRIPT', and the subtitle file (if any) in one ```srt block. "
                                  "Use the absolute paths above. The script runs from the working folder with bash after the editor reads it. "
                                  "Write outputs only in the output folder. Under `set -o pipefail` never pipe into `grep -q` "
                                  "(grep exits early, the writer gets SIGPIPE and the pipeline fails): capture the output first, "
                                  "e.g. `f=$(ffmpeg -hide_banner -filters 2>/dev/null); grep -qE '...' <<<\"$f\"`."
                                  + " Also write chapters.json in the output folder: a JSON list with one entry per cut in "
                                  "order, {\"cut_id\", \"title\" (a few words), \"start_in_video_s\", \"source_start_ms\", "
                                  "\"source_end_ms\"}, where start_in_video_s is where that cut begins in the finished video."
                                  + (" The records file has word_times: for each cut, every word with its start_ms and end_ms in "
                                     "the episode, read from the audio on this computer. Use them for exact cut and trim points; "
                                     "never ask for trim points by hand, and never download or install a speech model."
                                     if rec.get("word_times") else "")
                                  + _last_failure(paths)
                                  + _finish_instructions(prd.get("target_object_type"), paths["work"])}
    return Package("Production Engine", "PRODUCTION", prd.get("task_type") or "PRODUCTION", v, {"AST": 3}, {name: rec}, [EVIDENCE_TURN],
                   "PRODUCTION", facts=[f"Production task {pid}", f"Target {prd['target_object_id']} v{target.get('object_version')}",
                                        f"{len(rec['cuts'])} cuts", "ffprobe: " + ("found" if probes else "missing")])


# ---------------------------------------------------------------- starter text

def starter_text(pkg: Package, ep: str, task_id: str, now: str, blocks: dict[str, tuple[str, str]], eid_version: int) -> tuple[str, list[str]]:
    """Fill the Kit template for this component. Returns the text and any labels still unfilled."""
    tpl = kit.starter_path(pkg.component).read_text(encoding="utf-8")
    v = {k: x for k, x in pkg.values.items() if x is not None}
    v["COMPONENT"] = {"Verification Function": "Claim Verification Function"}.get(pkg.component, pkg.component)
    v["TASK ID"] = task_id
    for lab in ("TASK DATE AND TIME", "TASK DATE-TIME"):
        v[lab] = now
    rng = {p: (f"{a}–{b}" if a != b else a) for p, (a, b) in blocks.items()}
    if pkg.kind == "IM":
        v["RESERVED ID BLOCKS"] = f"EP: {ep} (already allocated; do not allocate another)\n" + "\n".join(f"{p}: {r}" for p, r in rng.items())
    elif pkg.kind == "QC":
        v["RESERVED IDS"] = f"QC: {rng.get('QC', 'NONE')}\n(No SFL IDs: propose new flags without an ID.)"
    elif pkg.kind == "VERIFY":
        v["RESERVED IDS"] = f"CLM: {rng.get('CLM', 'NONE')}"
    elif pkg.kind == "PRODUCTION":
        v["RESERVED IDS"] = f"AST: {rng.get('AST', 'NONE')}"
        v["AST"] = rng.get("AST", "NONE")
    else:
        labs = kit.labels(tpl)
        for p, r in rng.items():
            if p in labs:
                v[p] = r
        if "RESERVED IDS" in labs and not any(p in labs for p in rng):
            v["RESERVED IDS"] = "\n".join(f"{p}: {r}" for p, r in rng.items())
        for p in ("TOP", "STO", "INS", "CLM", "SFL", "OPP", "QTE", "QTV", "REL", "CUT", "PRD", "CAR", "SLD", "CMP", "SPK", "TRV", "SEG", "MAP", "MSC"):
            if p in labs and p not in v:
                v[p] = "NONE"
    v["CURRENT EID VERSION"] = v.get("CURRENT EID VERSION") or str(eid_version)
    text, unfilled = kit.fill(tpl, v)
    shape = OUTPUT_SHAPES[pkg.shape]
    text += ("\nWORKER SESSION (Kit F):\n"
             "- You are one fresh worker for this task only. You have read-only access to the files in this package and the Project Knowledge; "
             "do not open, list or change anything else.\n"
             f"- The time now is {now} (read from the clock). Every timestamp you write must be a real time no later than when you reply; never estimate a later time (DEF-004, DEF-005).\n"
             "- End your final reply with exactly one JSON block in this shape (every array holds complete records; use [] for none):\n"
             "```json\n" + json.dumps({**shape, "task_id": task_id}, indent=1) + "\n```\n")
    return text, unfilled


def as_bytes(x) -> bytes:
    if isinstance(x, bytes):
        return x
    if isinstance(x, str):
        return x.encode("utf-8")
    return json.dumps(x, indent=1, ensure_ascii=False).encode("utf-8")

"""Decide the next task from the dossier, in the pipeline order of Doc 04 and Doc 07 §12.5.

The planner only reads. It returns the next runnable steps and the human gates that hold
anything back. It never decides a human gate (Doc 04 §2.7, Doc 06 §8.4)."""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field

from .. import store, transcribe

FORMAT_COMPONENT = {"REEL": ("Reel Intelligence", "REEL_DEVELOPMENT", "reels", "reel_id"),
                    "CAROUSEL": ("Carousel Intelligence", "CAROUSEL_DEVELOPMENT", "carousels", "carousel_id"),
                    "COMPILATION": ("Compilation Intelligence", "COMPILATION_DEVELOPMENT", "compilations", "compilation_id"),
                    "QUOTE": ("Content Intelligence", "QUOTE_DEVELOPMENT", "quote_versions", "quote_version_id")}
ASSET_COLLS = {"reels": ("reel_id", "REEL", "Reel Intelligence"), "carousels": ("carousel_id", "CAROUSEL", "Carousel Intelligence"),
               "compilations": ("compilation_id", "COMPILATION", "Compilation Intelligence"),
               "quote_versions": ("quote_version_id", "QUOTE_VERSION", "Content Intelligence")}
SINGLE_EPISODE_OFF = {"COMPILATION"}   # made across episodes instead (app/crossep.py), never inside one episode
DONE_VERIFICATION = {"VERIFIED", "PARTIALLY_VERIFIED", "DISPUTED", "FALSE", "UNVERIFIABLE", "OUTDATED", "NOT_CHECKABLE"}


@dataclass
class Step:
    kind: str                  # IM, TI, DISCOVERY, CLAIM_SWEEP, VERIFY, DEVELOP, STATUS_WRITE, QC, REVISION
    component: str
    title: str                 # plain English, for the Run panel
    reason: str                # the rule that makes this the next step
    targets: dict = field(default_factory=dict)
    needs_agent: bool = True   # False for operator-owned steps (status writes)

    def to_dict(self):
        return asdict(self)


@dataclass
class Gate:
    kind: str
    title: str
    reason: str
    blocks: str = "everything after it"
    targets: dict = field(default_factory=dict)   # what the gate's action works on, for the Run page

    def to_dict(self):
        return asdict(self)


def _no_transcript_hint(ep: str) -> str:
    if transcribe.choice(ep) == "own":
        return "You chose to add this episode's transcript yourself: add it on the Sources page."
    if transcribe.status()["available"]:
        return "Add the transcript on the Sources page, or press Transcribe there to make one from the video or audio."
    return "Add the transcript on the Sources page. Automatic transcription isn't set up on this computer yet."


def _source_files(ep):
    d = store.episode_dir(ep)
    out = []
    for sub in ("Source Media", "Original Transcript"):
        if (d / sub).is_dir():
            out += [(sub, f.name) for f in sorted((d / sub).iterdir())
                    if f.is_file() and not f.name.endswith((".import.json", ".ffprobe.json"))]
    return out


def _starters(ep) -> dict[str, str]:
    """task_id -> starter text, for every task already transferred in this episode."""
    out = {}
    root = store.episode_dir(ep) / "Component Outputs"
    for p in root.glob("*/TSK_*/OUT/TSK_*_starter.txt"):
        out[p.parent.parent.name] = p.read_text(encoding="utf-8", errors="replace")
    for p in root.glob("*/TSK_*_starter.txt"):
        out.setdefault(p.name.split("_starter")[0], p.read_text(encoding="utf-8", errors="replace"))
    return out


def _wrapped_up(ep) -> str | None:
    p = store.episode_dir(ep) / "Human Decisions and Approvals" / "decision_log.md"
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) > 2 and cells[1].startswith("Change request:"):
                return None   # newer than any wrap-up (rows are newest first): the editor reopened the episode
            if len(cells) > 2 and cells[1].lower().startswith("reopen"):
                return None   # the editor reopened the episode
            if len(cells) > 2 and cells[1].lower().startswith("wrap up"):
                if _added_since(ep, cells[0]):
                    return None   # a new video or audio added after the wrap-up reopens it (Shashank, 2026-12-11)
                return f"{cells[0][:16].replace('T', ' ')}: “{cells[1]}”"
    return None


def _added_since(ep, when: str) -> bool:
    """Was a video, audio or transcript imported after this time? Ritu (EP_0001) was wrapped up as a test with no audio;
    adding her master cut later must bring the episode back, not leave it stopped."""
    for rec in (store.episode_dir(ep) / "Source Media").glob("*.import.json"):
        try:
            r = json.loads(rec.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if (r.get("imported_at") or "") > when and (rec.parent / (r.get("file_name") or "")).is_file():
            return True
    return False


def quote_picks(ep: str) -> dict[str, bool]:
    """QTV id -> True (goes to QC) or False (does not), from the decision log rows "Quote pick: QTV_x goes to QC"."""
    out: dict[str, bool] = {}
    p = store.episode_dir(ep) / "Human Decisions and Approvals" / "decision_log.md"
    if not p.exists():
        return out
    for line in reversed(p.read_text(encoding="utf-8").splitlines()):   # newest rows are at the top; read oldest first
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) > 2:
            m = re.match(r"Quote pick: (QTV_\d+) (goes|does not go) to QC", cells[1])
            if m:
                out[m.group(1)] = m.group(2) == "goes"
    return out


MEDIA_TYPES = ("MASTER_VIDEO", "MASTER_AUDIO", "CAMERA_ANGLE")


def _media(eid):
    return [x for x in eid.get("source_assets") or [] if x.get("asset_type") in MEDIA_TYPES and x.get("availability_status") == "AVAILABLE"]


def selected_formats(eid: dict) -> dict[str, list[str]]:
    """Opportunity -> formats the editor chose at HUMAN_SHORTLIST (the approval's condition)."""
    out: dict[str, list[str]] = {}
    for a in eid.get("approvals") or []:
        if a.get("approval_type") == "EDITORIAL" and a.get("approval_status") == "APPROVED" and str(a.get("object_id", "")).startswith("OPP_"):
            for c in a.get("conditions") or []:
                m = re.search(r"Develop only these format recommendations:\s*(.+)", c or "")
                if m:
                    out.setdefault(a["object_id"], [])
                    out[a["object_id"]] += [f.strip().rstrip(".") for f in m.group(1).split(",") if f.strip()]
    return out


def assets_for(eid: dict, opp: dict, fmt: str) -> list[dict]:
    comp, ttype, coll, idf = FORMAT_COMPONENT[fmt]
    if fmt == "QUOTE":
        qids = set(opp.get("source_quote_ids") or [])
        return [q for q in eid.get("quote_versions") or [] if q.get("quote_id") in qids]
    return [a for a in eid.get(coll) or [] if a.get("opportunity_id") == opp["opportunity_id"]]


def _latest_qc(eid, oid, version, stages=("INITIAL", "REVISION", None)):
    """The EVALUATION_SUMMARY for this object version, latest first (editorial stages unless others are asked for)."""
    sums = [q for q in eid.get("qc_records") or [] if q.get("object_id") == oid and q.get("qc_type") == "EVALUATION_SUMMARY"
            and q.get("evaluation_stage") in stages]
    cur = [q for q in sums if q.get("object_version") == version]
    return (cur or [None])[-1], (sums or [None])[-1]


def plan(ep: str, eid: dict | None = None) -> dict:
    """eid: plan from a given dossier state (a history snapshot) instead of the current one; for tests."""
    historic = eid is not None
    eid = eid or store.load_eid(ep)
    files = _source_files(ep)
    starters = _starters(ep)
    steps: list[Step] = []
    gates: list[Gate] = []

    def result():
        # Changes the editor asked for go first: they are the newest, most specific request.
        # Then reels: Shashank, 2026-12-10, "from now on, the reels go first" (their checks and video cuts before
        # carousels and quote cards). Only steps that are ready now are reordered, so nothing runs before what it needs.
        steps.sort(key=lambda s: (not s.targets.get("change_request"), not _is_reel(s)))
        return {"episode_id": ep, "eid_version": eid.get("eid_version"),
                "next": steps[0].to_dict() if steps else None,
                "steps": [s.to_dict() for s in steps], "gates": [g.to_dict() for g in gates]}

    wrap = None if historic else _wrapped_up(ep)
    if wrap:
        gates.append(Gate("WRAPPED_UP", "You wrapped up this episode, so the engine won't run on it",
                          f"Decision log, {wrap}"))
        return result()

    has_transcript_file = any(f[0] == "Original Transcript" for f in files)
    sa = eid.get("source_assets") or []
    registered = {a.get("original_filename") or a.get("file_name") for a in sa}
    unregistered = [f for f in files if f[1] not in registered]

    # 1. Registration (Doc 09)
    if not sa or unregistered:
        if not files:
            gates.append(Gate("SOURCE", "Waiting for the episode's files",
                              "Add the video or audio and the transcript on the Sources page."))
            return result()
        if not has_transcript_file and not eid.get("transcript_versions"):
            busy = transcribe.active(ep)
            if busy:  # register the media and the transcript together, once the transcript exists
                gates.append(Gate("TRANSCRIBING", "Transcribing the episode on this computer", busy["message"]))
                return result()
            gates.append(Gate("TRANSCRIPT", "Waiting for a transcript", _no_transcript_hint(ep)))
        steps.append(Step("IM", "Input Manager", "Register the episode's files",
                          "Doc 09: every supplied file is registered as a source asset before any analysis",
                          {"files": [f"{a}/{b}" for a, b in unregistered]}))
        return result()

    # 2. Transcript (Doc 10)
    trvs = eid.get("transcript_versions") or []
    if not trvs:
        if not has_transcript_file:
            busy = transcribe.active(ep)
            gates.append(Gate("TRANSCRIBING", "Transcribing the episode on this computer", busy["message"]) if busy else
                         Gate("TRANSCRIPT", "Waiting for a transcript", _no_transcript_hint(ep)))
            return result()
        steps.append(Step("TI", "Transcript Intelligence", "Build the working transcript and speakers",
                          "Doc 10: the transcript stages come after registration"))
        return result()
    if not any(t.get("version_status") == "APPROVED" for t in trvs):
        gates.append(Gate("TRANSCRIPT_ACCEPTANCE", "Accept the working transcript and confirm the speakers",
                          "Doc 04 human gate: nothing is analysed until you accept the transcript"))
        return result()

    # 3. Discovery (Doc 11)
    opps = eid.get("content_opportunities") or []
    if not opps:
        steps.append(Step("DISCOVERY", "Content Intelligence", "Find the episode's ideas, claims, quotes and flags",
                          "Doc 11 DISCOVERY runs once the transcript is accepted"))
        return result()

    drafts = [o["opportunity_id"] for o in opps if o.get("recommendation_status") == "DRAFT"]
    if drafts and not any(o.get("recommendation_status") == "UNDER_REVIEW" for o in opps) and not selected_formats(eid):
        steps.append(Step("STATUS_WRITE", "Orchestration", f"Put the {len(drafts)} ideas up for your shortlist (status UNDER_REVIEW)",
                          "Doc 04: Orchestration presents discovery's ideas for HUMAN_SHORTLIST", {"object_ids": drafts}, needs_agent=False))
        return result()

    chosen = selected_formats(eid)
    under = [o["opportunity_id"] for o in opps if o.get("recommendation_status") == "UNDER_REVIEW"]
    if under:
        gates.append(Gate("SHORTLIST", f"Choose from {len(under)} ideas (shortlist)",
                          "Doc 04 §2.7 HUMAN_SHORTLIST: only you select what gets developed",
                          blocks="development of the ideas still waiting" if chosen else "everything after it"))
    if not chosen:
        return result()

    flags = {f["flag_id"]: f for f in eid.get("sensitivity_flags") or []}
    from . import settings as cfg
    claims = {c["claim_id"]: c for c in eid.get("factual_claims") or [] if not cfg.skips_fact_check(ep, eid, c)}
    by_opp = {o["opportunity_id"]: o for o in opps}

    # "How much to make" also stops development once that many pieces exist (Shashank, 2026-12-14: "we have enough
    # reels, start cutting"): the pieces already made go on to their checks and cutting instead.
    limits = cfg.pieces_for(ep)

    def at_limit(fmt: str) -> bool:
        cap = limits.get(fmt) or 0
        coll, idf = FORMAT_COMPONENT[fmt][2], FORMAT_COMPONENT[fmt][3]
        return bool(cap) and len({a.get(idf) for a in eid.get(coll) or []}) >= cap

    # 4. Per selected idea: claim sweep, verification of high-impact claims, development
    for oid, fmts in chosen.items():
        o = by_opp.get(oid)
        if not o:
            continue
        open_flags = [fid for fid in o.get("sensitivity_flag_ids") or []
                      if flags.get(fid, {}).get("requires_human_review") and flags[fid].get("review_status") not in ("APPROVED", "APPROVED_WITH_MODIFICATIONS", "REJECTED")]
        if open_flags:
            gates.append(Gate("FLAG_REVIEW", f"Review the sensitivity flags on {oid}: {', '.join(open_flags)}",
                              "Doc 06 §8.4: flags needing review are decided by a person", blocks=f"development of {oid}"))
            continue
        # COMPILATION is never developed from one episode (Shashank, 2026-12-11: cross-episode only; app/crossep.py)
        todo = [f for f in fmts if f in FORMAT_COMPONENT and f not in SINGLE_EPISODE_OFF and not assets_for(eid, o, f)]
        if not todo:
            continue
        swept = any("CLAIM_SWEEP" in s and oid in s for s in starters.values()) or cfg.load().get("fact_check") == "off"
        if not swept:
            steps.append(Step("CLAIM_SWEEP", "Content Intelligence", f"Check {oid}'s segments for claims not registered yet",
                              "DEF-007: sweep the segments each selected idea uses before development",
                              {"opportunity_id": oid}))
            continue
        hi = [cid for cid in o.get("claim_ids") or [] if claims.get(cid, {}).get("is_high_impact")
              and claims[cid].get("verification_status") not in DONE_VERIFICATION]
        if hi:
            steps.append(Step("VERIFY", "Verification Function", f"Fact-check {len(hi)} high-impact claim(s) for {oid}",
                              "Doc 05 §4.0: high-impact claims are verified at development acceptance",
                              {"claim_ids": hi, "dispatch_reason": "High-impact claim at development acceptance", "opportunity_id": oid}))
            continue
        for f in todo:
            if at_limit(f):
                continue
            comp, ttype, _, _ = FORMAT_COMPONENT[f]
            steps.append(Step("DEVELOP", comp, f"Develop the {f.lower()} for {oid}",
                              f"Selected at HUMAN_SHORTLIST; {comp} develops it", {"opportunity_id": oid, "format": f, "task_type": ttype}))

    picks = {} if historic else quote_picks(ep)
    from .. import change_request
    asked = {} if historic else change_request.open_for(ep, eid)
    # 5. Per developed piece: verification of the claims it uses, status write, QC, revision
    for coll, (idf, otype, comp) in ASSET_COLLS.items():
        for a in eid.get(coll) or []:
            aid, v = a[idf], a.get("object_version")
            cur_sum, last_sum = _latest_qc(eid, aid, v)
            if aid in asked:
                # The editor asked for changes to this version (decision log): revise it with their words.
                steps.append(Step("REVISION", comp, f"Revise {aid}: make the changes you asked for",
                                  "You asked for changes (decision log)",
                                  {"object_id": aid, "object_type": otype, "change_request": asked[aid]}))
                continue
            if otype == "QUOTE_VERSION" and not historic:
                # Shashank's rule (2026-12-10): quote cards skip the quality check; his Approve is the only gate
                if picks.get(aid) is False:
                    continue
                ed = [x for x in eid.get("approvals") or [] if x.get("object_id") == aid and x.get("approval_type") == "EDITORIAL"
                      and x.get("object_version") == v]
                if not ed:
                    gates.append(Gate("APPROVAL", f"Accept {aid} (quote cards skip the quality check: your rule)",
                                      "Shashank, 2026-12-10: quote cards don't get a quality check", blocks=aid,
                                      targets={"object_id": aid, "approval_type": "EDITORIAL"}))
                continue
            if not cur_sum and not historic:
                from .. import approved as approved_mod
                cur_sum = approved_mod.carried_qc(ep, eid, aid)  # format/timing change only: the last full check stands
            if otype == "QUOTE_VERSION" and not last_sum and picks.get(aid) is False:
                continue
            if otype == "QUOTE_VERSION" and not last_sum and aid not in picks:
                # Which quote versions go on to QC is an editorial choice; the documents don't say the engine makes it.
                gates.append(Gate("QUOTE_PICK", f"Choose whether {aid} goes to QC",
                                  "Quote development makes several versions; you pick which ones go on", blocks=aid,
                                  targets={"object_id": aid}))
                continue
            if cur_sum and cur_sum.get("qc_outcome") in ("PASS", "PASS_WITH_NOTES"):
                ed = [x for x in eid.get("approvals") or [] if x.get("object_id") == aid and x.get("approval_type") == "EDITORIAL"]
                if not ed:
                    gates.append(Gate("APPROVAL", f"Accept {aid} (editorial approval)",
                                      "Doc 04: only you accept a piece after QC", blocks=f"{aid}",
                                      targets={"object_id": aid, "approval_type": "EDITORIAL"}))
                continue
            if cur_sum and cur_sum.get("qc_outcome") == "HUMAN_REVIEW_REQUIRED" and not historic and \
                    cfg.load().get("fact_check") == "off":
                if any(x.get("object_id") == aid and x.get("approval_type") == "EDITORIAL" and x.get("object_version") == v
                       and x.get("approval_status") == "APPROVED" for x in eid.get("approvals") or []):
                    continue  # the editor approved it: that was the review, so it goes on to production
                gates.append(Gate("HUMAN_REVIEW", f"{aid}: your Approve is the review its quality check asked for",
                                  "Shashank, 2026-12-10: the editor's Approve counts as QC's human review", blocks=aid,
                                  targets={"object_id": aid}))
                continue
            if cur_sum and cur_sum.get("qc_outcome") == "HUMAN_REVIEW_REQUIRED" and not historic:
                from .. import guest_words
                if guest_words.pending(ep, eid, aid):
                    gates.append(Gate("GUEST_WORDS", f"OK {aid}'s guest claims as the guest's own words",
                                      "Doc 05 §5A.2: high-impact claims need verification or a person's decision", blocks=aid,
                                      targets={"object_id": aid}))
                    continue
                signed_at = max((x.get("decision_at") or "" for x in eid.get("approvals") or []
                                 if x.get("approval_type") == "FACTUAL_VERIFICATION" and x.get("object_id") in (a.get("claim_ids") or [])),
                                default="")
                if signed_at > (cur_sum.get("reviewed_at") or ""):
                    steps.append(Step("QC", "Quality Control", f"Quality check {aid} again after your decision",
                                      "Doc 06: the person's decision is recorded, so QC evaluates the version again",
                                      {"object_id": aid, "object_type": otype, "object_version": v, "stage": "INITIAL"}))
                    continue
            if cur_sum and cur_sum.get("qc_outcome") == "HUMAN_REVIEW_REQUIRED":
                # QC found nothing to fix but a person has to decide something first: wait for the editor, don't re-check
                gates.append(Gate("HUMAN_REVIEW", f"{aid}'s quality check needs your decision",
                                  "Doc 06: HUMAN_REVIEW_REQUIRED waits for a person", blocks=aid,
                                  targets={"object_id": aid, "qc_evaluation_id": cur_sum.get("qc_evaluation_id")}))
                continue
            if cur_sum and cur_sum.get("qc_outcome") in ("REVISION_REQUIRED", "FAIL"):
                steps.append(Step("REVISION", comp, f"Revise {aid} after QC", "Doc 06 §6.3: QC asked for a revision",
                                  {"object_id": aid, "object_type": otype, "qc_evaluation_id": cur_sum.get("qc_evaluation_id")}))
                continue
            if not historic and cfg.load().get("fact_check") == "off":
                from .. import guest_words
                if guest_words.pending(ep, eid, aid):
                    # fact-checking is off: the claims this piece uses are signed off as said in the episode before QC
                    gates.append(Gate("GUEST_WORDS", f"Sign off {aid}'s claims as said in the episode",
                                      "Fact-checking is off (your setting)", blocks=aid, targets={"object_id": aid}))
                    continue
            in_piece = list(dict.fromkeys((a.get("claim_ids") or []) + [p_.get("claim_id") for p_ in a.get("claim_presentations") or []]))
            used = [cid for cid in in_piece if cid in claims and (
                claims[cid].get("verification_status") not in DONE_VERIFICATION
                # a check of an earlier version of the claim doesn't count (validator rule; QC's CLAIM_UNRESOLVED)
                or (claims[cid].get("verified_claim_version") not in (None, claims[cid].get("object_version"))))]
            if used:
                steps.append(Step("VERIFY", "Verification Function", f"Fact-check {len(used)} claim(s) used by {aid}",
                                  "Doc 05 §4.0: claims used by an asset are verified before QC",
                                  {"claim_ids": used, "dispatch_reason": "Claims used by an asset submitted to QC", "object_id": aid}))
                continue
            if cur_sum and not historic:
                # This version already had a QC that didn't pass and nothing above applies. Check it again only if something
                # changed since (a sign-off or a fact-check); otherwise the same QC would give the same answer again.
                since = cur_sum.get("reviewed_at") or ""
                signed = any((x.get("decision_at") or "") > since for x in eid.get("approvals") or []
                             if x.get("object_id") in [aid] + in_piece)
                updated = any((x.get("timestamp") or "") > since for x in eid.get("activity_log") or []
                              if x.get("object_id") in in_piece and x.get("action") in ("OBJECT_UPDATED", "VERIFICATION_RECORDED", "STATUS_CHANGED_BY_RULE"))
                same_v = [q for q in eid.get("qc_records") or [] if q.get("object_id") == aid
                          and q.get("qc_type") == "EVALUATION_SUMMARY" and q.get("object_version") == v]
                # A sign-off after the last check always earns one more check; other record changes at most 3 checks a version
                if not (signed or (updated and len(same_v) < 3)):
                    gates.append(Gate("QC_STUCK", f"{aid}'s quality check came back {cur_sum.get('qc_outcome')} and checking again won't change it",
                                      (cur_sum.get("notes") or "")[:400], blocks=aid, targets={"object_id": aid}))
                    continue
            stage = "REVISION" if last_sum and last_sum.get("object_version") != v else "INITIAL"
            # A piece the editor already accepted keeps ACCEPTED while a revision of it is checked (ACCEPTED can't go back
            # to UNDER_REVIEW): its quality check runs straight away (Dean's reels after format A, 2026-12-10)
            how = qc_dispatch(a.get("recommendation_status"), otype)
            if how == "skip":
                continue  # rejected or archived: nothing to check
            if how == "write":
                steps.append(Step("STATUS_WRITE", "Orchestration", f"Send {aid} to QC (status UNDER_REVIEW)",
                                  "Doc 04: Orchestration sets UNDER_REVIEW before QC", {"object_id": aid}, needs_agent=False))
                continue
            steps.append(Step("QC", "Quality Control", f"Quality check {aid} ({stage.lower()})",
                              f"Doc 06 §4A: {stage} evaluation of the current version",
                              {"object_id": aid, "object_type": otype, "object_version": v, "stage": stage}))

    # 6. Production (Doc 02 §28, Doc 16): one production task per developed reel or compilation
    _production(eid, steps, gates, None if historic else ep)
    return result()


def qc_dispatch(status, otype: str) -> str:
    """How a piece reaches QC: "write" (UNDER_REVIEW first), "qc" (straight away) or "skip". Uses the status write's own
    rules, so the planner never plans a write that will be refused."""
    from .orchestration import QC_DIRECT, QC_FROM
    if otype == "QUOTE_VERSION" or status in QC_DIRECT:
        return "qc"
    return "write" if status in QC_FROM else "skip"


def _is_reel(s) -> bool:
    t = s.targets or {}
    return (str(t.get("object_id") or "").startswith("REL_") or (t.get("format") or "").upper() == "REEL"
            or bool(re.search(r"\bREL_\d{4}\b", s.title or "")))


ASSET_BY_TYPE = {"REEL": ("reels", "reel_id"), "COMPILATION": ("compilations", "compilation_id"),
                 "DISTRIBUTION_ASSET": ("distribution_assets", "distribution_asset_id")}


def _production(eid, steps, gates, ep_for_carry=None):
    prds = eid.get("production_tasks") or []
    if not prds:
        return
    media = _media(eid)
    approvals = eid.get("approvals") or []

    def approved(oid, v, kind):
        return any(a for a in approvals if a.get("object_id") == oid and a.get("object_version") == v and a.get("approval_type") == kind
                   and a.get("approval_status") in ("APPROVED", "APPROVED_WITH_MODIFICATIONS"))

    for t in prds:
        pid, st = t["production_task_id"], t.get("production_status")
        if st in ("COMPLETED",):
            outs = t.get("output_asset_ids") or []
            tid, tv = t.get("target_object_id"), t.get("target_object_version")
            cur, _ = _latest_qc(eid, tid, tv, stages=("POST_PRODUCTION",))
            if not cur:
                steps.append(Step("QC", "Quality Control", f"Quality check the rendered {tid} ({', '.join(outs) or 'output'})",
                                  "Doc 06 §4A: POST_PRODUCTION evaluation of the rendered output",
                                  {"object_id": tid, "object_type": t.get("target_object_type"), "object_version": tv,
                                   "stage": "POST_PRODUCTION", "production_task_id": pid}))
            continue
        if st == "FAILED":
            gates.append(Gate("PRODUCTION", f"{pid} failed in production", "Doc 16 §15: look at its execution log and decide what happens next",
                              blocks=pid))
            continue
        coll, idf = ASSET_BY_TYPE.get(t.get("target_object_type"), (None, None))
        target = next((a for a in eid.get(coll) or [] if a.get(idf) == t.get("target_object_id")), None) if coll else None
        if not target:
            continue
        tid, cur_v = t["target_object_id"], target.get("object_version")
        if t.get("target_object_version") != cur_v:
            # Doc 02 §28.4: a task targets an exact version; when the target changes, it is replaced, never retargeted.
            newer = [x for x in prds if x.get("target_object_id") == tid and x.get("target_object_version") == cur_v]
            if not newer and st != "BLOCKED":
                gates.append(Gate("PRODUCTION", f"{pid} targets {tid} v{t.get('target_object_version')}, but {tid} is now v{cur_v}",
                                  "Doc 02 §28.4: the old task is blocked and a replacement task is needed. Auto-run makes it by itself",
                                  blocks=pid, targets={"production_task_id": pid, "auto": True}))
            continue
        ed_sum, _ = _latest_qc(eid, tid, cur_v)
        if not ed_sum and ep_for_carry:
            from .. import approved as approved_mod
            ed_sum = approved_mod.carried_qc(ep_for_carry, eid, tid)
        from ..approved import READY as EDITOR_READY  # the same rule as the editor's Approve (PR 43)
        if not (ed_sum and ed_sum.get("qc_outcome") in EDITOR_READY) or not approved(tid, cur_v, "EDITORIAL"):
            continue                                   # still in editorial review: section 5 handles it
        if not media:
            gates.append(Gate("PRODUCTION", f"{pid} needs the episode's video or audio",
                              "Doc 16: production runs only on supplied media. Upload it on the Media page; the Input Manager registers it",
                              blocks=pid, targets={"media": True}))
            continue
        if not approved(tid, cur_v, "PRODUCTION"):
            gates.append(Gate("APPROVAL", f"Approve {tid} v{cur_v} for production ({pid})",
                              "Doc 04: only you release a piece to production", blocks=pid,
                              targets={"object_id": tid, "approval_type": "PRODUCTION"}))
            continue
        pre, _ = _latest_qc(eid, tid, cur_v, stages=("PRE_PRODUCTION",))
        if not pre:
            steps.append(Step("QC", "Quality Control", f"Pre-production check of {tid} v{cur_v}",
                              "Doc 06 §4A: PRE_PRODUCTION evaluation before rendering",
                              {"object_id": tid, "object_type": t.get("target_object_type"), "object_version": cur_v,
                               "stage": "PRE_PRODUCTION", "production_task_id": pid}))
            continue
        if pre.get("qc_outcome") not in ("PASS", "PASS_WITH_NOTES"):
            gates.append(Gate("PRODUCTION", f"Pre-production QC of {tid} returned {pre.get('qc_outcome')}",
                              "Doc 06: decide whether the piece is revised before production", blocks=pid))
            continue
        from .orchestration import READY_FROM
        if st in READY_FROM:
            steps.append(Step("STATUS_WRITE", "Orchestration", f"Mark {pid} ready for production (status READY)",
                              "Doc 02 §28.3: Orchestration sets READY once approvals, QC and media are in place",
                              {"production_task_id": pid, "format": t.get("target_object_type")}, needs_agent=False))
            continue
        if st in ("READY", "IN_PROGRESS") and t.get("target_object_type") == "REEL" and ep_for_carry:
            from .. import music
            from ..making import _made
            if music.on() and not music.tracks() and not _made(ep_for_carry, [t]):  # a reel already cut keeps going
                gates.append(Gate("MUSIC", f"Add music tracks before {tid} is cut",
                                  "Shashank, 2026-12-10: reels get background music from the Music Library", blocks=pid,
                                  targets={"music": True}))
                continue
        if st in ("READY", "IN_PROGRESS"):
            steps.append(Step("PRODUCTION", "Production Engine", f"Render {tid} v{cur_v} ({pid})",
                              "Doc 16: two passes, validate and prepare, then evidence and records",
                              {"production_task_id": pid, "object_id": tid, "object_version": cur_v}))

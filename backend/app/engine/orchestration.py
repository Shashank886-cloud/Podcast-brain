"""Orchestration status writes (Doc 04): the transitions the Orchestration Layer owns, logged, as editor-visible actions.

  * UNDER_REVIEW for discovery's ideas (HUMAN_SHORTLIST) and for a developed piece before QC;
  * PENDING_VERIFICATION for the claims a verification task is dispatched on;
  * processing_status ANALYZING when discovery is dispatched;
  * production_status READY for a production task once its readiness checks hold (Doc 16 §6.2).

Each one goes through the usual write sequence. Under the G-24 convention a status change does not raise object_version.
TASK_DISPATCHED entries are written with the dispatch writes, as in EP_0001.
"""
from __future__ import annotations

from .. import actions
from ..actions import ActionError, Builder

ACTOR = "Operator Console (Orchestration Layer)"


def _stamp(b: Builder):
    b.eid["activity_log"][-1]["actor"] = ACTOR


def _status(b: Builder, coll: str, idf: str, otype: str, oid: str, field: str, want_from: tuple, to: str, reason: str):
    rec = b.find(coll, idf, oid)
    cur = rec.get(field)
    if cur not in want_from:
        raise ActionError(f"{oid} is {cur}, so it can't move to {to}.")
    b.set_field(rec, oid, otype, field, to)
    b.activity("STATUS_CHANGED_BY_RULE", oid, otype, rec.get("object_version"), f"{field} {cur}", f"{field} {to} (no version increment, G-24 convention)",
               reason, "Orchestration Layer")
    _stamp(b)


def _dispatched(b: Builder, oid: str, otype: str, why: str):
    b.activity("TASK_DISPATCHED", oid, otype, None, None, None, why, "Orchestration Layer")
    _stamp(b)


# What each status write accepts. The planner reads these same tuples, so it never plans a write the write will refuse
# (Dean, 2026-12-10: an ACCEPTED reel was planned for UNDER_REVIEW and auto-run sat idle).
QC_FROM = ("DRAFT", "REVISION_REQUIRED", None)
QC_DIRECT = ("UNDER_REVIEW", "ACCEPTED", None)  # already in review, or accepted and revised: QC runs without a write
READY_FROM = ("NOT_READY", "AWAITING_APPROVAL", "BLOCKED", None)

ASSET = {"REL": ("reels", "reel_id", "REEL"), "CAR": ("carousels", "carousel_id", "CAROUSEL"),
         "CMP": ("compilations", "compilation_id", "COMPILATION")}


def build_status_write(b: Builder, p: dict) -> str:
    kind = p.get("kind")
    if kind == "SHORTLIST_UNDER_REVIEW":
        ids = p.get("object_ids") or []
        for oid in ids:
            _status(b, "content_opportunities", "opportunity_id", "CONTENT_OPPORTUNITY", oid, "recommendation_status", ("DRAFT",),
                    "UNDER_REVIEW", "Doc 04: discovery's ideas presented for HUMAN_SHORTLIST")
        return f"{len(ids)} idea(s) put up for your shortlist (UNDER_REVIEW)"
    if kind == "QC_UNDER_REVIEW":
        oid = p.get("object_id") or ""
        coll, idf, otype = ASSET.get(oid.split("_")[0], (None, None, None))
        if not coll:
            raise ActionError(f"{oid} is not a reel, carousel or compilation.")
        _status(b, coll, idf, otype, oid, "recommendation_status", QC_FROM, "UNDER_REVIEW",
                "Doc 04: Orchestration sets UNDER_REVIEW before QC")
        _dispatched(b, oid, otype, "Quality Control task dispatched")
        return f"{oid} sent to QC (UNDER_REVIEW)"
    if kind == "PENDING_VERIFICATION":
        ids = p.get("claim_ids") or []
        for cid in ids:
            _status(b, "factual_claims", "claim_id", "FACTUAL_CLAIM", cid, "verification_status", ("NOT_CHECKED",),
                    "PENDING_VERIFICATION", p.get("reason") or "Verification task dispatched (Doc 05 §4.0)")
            _dispatched(b, cid, "FACTUAL_CLAIM", "Verification task dispatched")
        return f"{len(ids)} claim(s) sent for verification (PENDING_VERIFICATION)"
    if kind == "ANALYZING":
        ep = b.eid["episode"]
        cur = ep.get("processing_status")
        if cur == "ANALYZING":
            raise ActionError("The episode is already ANALYZING.")
        b.set_field(ep, b.ep, "EPISODE", "processing_status", "ANALYZING")
        b.activity("STATUS_CHANGED_BY_RULE", b.ep, "EPISODE", ep.get("object_version"), f"processing_status {cur}",
                   "processing_status ANALYZING (no version increment, G-24 convention)", "Content Intelligence discovery dispatched (Doc 04 §2.6)",
                   "Orchestration Layer")
        _stamp(b)
        _dispatched(b, b.ep, "EPISODE", "Content Intelligence DISCOVERY dispatched")
        return "Episode set to ANALYZING; discovery dispatched"
    if kind == "PRODUCTION_READY":
        pid = p.get("production_task_id") or ""
        prd = b.find("production_tasks", "production_task_id", pid)
        coll, idf, _ = ASSET.get(str(prd.get("target_object_id")).split("_")[0], (None, None, None))
        tgt = b.find(coll, idf, prd["target_object_id"]) if coll else None
        if not tgt or tgt.get("object_version") != prd.get("target_object_version"):
            raise ActionError(f"{pid} was made for {prd.get('target_object_id')} v{prd.get('target_object_version')}, which is no longer the "
                              "current version (Doc 02 §28.4 rule 4). It needs a new production task from a revision.")
        _status(b, "production_tasks", "production_task_id", "PRODUCTION_TASK", pid, "production_status",
                READY_FROM, "READY", "Doc 16 §6.2: readiness checks hold (approvals, PRE_PRODUCTION QC, media)")
        return f"{pid} is READY for production"
    raise ActionError(f"Unknown status write {kind}.")


actions.register("status_write", build_status_write)


def params_for(step: dict) -> dict | None:
    """The status write a planner step needs, before or instead of an agent task."""
    t = step.get("targets") or {}
    k = step.get("kind")
    if k == "STATUS_WRITE" and t.get("object_ids"):
        return {"kind": "SHORTLIST_UNDER_REVIEW", "object_ids": t["object_ids"]}
    if k == "STATUS_WRITE" and t.get("object_id"):
        return {"kind": "QC_UNDER_REVIEW", "object_id": t["object_id"]}
    if k == "STATUS_WRITE" and t.get("production_task_id"):
        return {"kind": "PRODUCTION_READY", "production_task_id": t["production_task_id"]}
    return None


def dispatch_params(ep_eid: dict, step: dict) -> dict | None:
    """Status writes that go with dispatching an agent task (EP_0001: ANALYZING at discovery, PENDING_VERIFICATION at verification)."""
    t = step.get("targets") or {}
    if step.get("kind") == "DISCOVERY" and (ep_eid.get("episode") or {}).get("processing_status") != "ANALYZING":
        return {"kind": "ANALYZING"}
    if step.get("kind") == "VERIFY":
        claims = {c["claim_id"]: c for c in ep_eid.get("factual_claims") or []}
        todo = [c for c in t.get("claim_ids") or [] if claims.get(c, {}).get("verification_status") == "NOT_CHECKED"]
        if todo:
            return {"kind": "PENDING_VERIFICATION", "claim_ids": todo, "reason": t.get("dispatch_reason")}
    return None


def run_write(ep: str, params: dict) -> dict:
    """Preview and confirm in one go, for writes the engine makes itself. Stops (raises) if validation would add errors."""
    pv = actions.preview(ep, "status_write", params)
    if not pv["can_confirm"]:
        raise ActionError(pv["blocked_reason"] or "The status change would add validation errors.")
    out = actions.confirm(ep, pv["preview_id"])
    if not out.get("ok"):
        raise ActionError(out.get("message") or "The status change could not be stored.")
    return out

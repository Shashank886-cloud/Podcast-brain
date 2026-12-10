"""Merge a finished task's replies into the dossier (Operator Runbook §5.6–5.12), as an editor action.

It plugs into the Milestone 2 write sequence (actions.preview / actions.confirm), so a merge goes
candidate → validate_eid.py --previous → reserve ACT → check-ids → snapshot → checkpoint like every other change.

What this module adds:
  * combine the task's replies (parts, steps, batches) into one proposal, flagging any record that two replies disagree on;
  * the proposal check: validate_eid.py CURRENT --proposal … --source-agent … (rules 22, 28 and 44);
  * the mechanical merge with workspace.py merge, keeping only the records the editor accepts
    (a rejected record gets an UPDATE_REJECTED activity entry with the editor's reason);
  * link requests (Doc 11 §21.12, Doc 12 §22A) applied only when the editor ticks them;
  * the Orchestration status write after registration (processing_status INGESTED, Doc 04 §2.6);
  * afterwards: the task's reservations closed with the last ID used, the proposal report and SYNC.md in the task folder.

It never edits an agent's findings, never changes verification statuses or QC outcomes, and leaves an episode
change request for the transcript acceptance decision, as in EP_0001.
"""
from __future__ import annotations

import importlib.util
import json
import re
import sys
import tempfile
from pathlib import Path

from .. import actions, store
from ..config import library, workspace_root
from . import runner

PREFIX_TYPE = {"EP": "EPISODE", "AST": "SOURCE_ASSET", "TRV": "TRANSCRIPT_VERSION", "SPK": "SPEAKER", "MAP": "CONVERSATION_MAP",
               "SEG": "TRANSCRIPT_SEGMENT", "MSC": "MAP_SECTION", "TOP": "TOPIC", "STO": "STORY", "INS": "INSIGHT",
               "CLM": "FACTUAL_CLAIM", "SFL": "SENSITIVITY_FLAG", "QTE": "QUOTE", "OPP": "CONTENT_OPPORTUNITY",
               "QTV": "QUOTE_VERSION", "REL": "REEL", "CAR": "CAROUSEL", "CMP": "COMPILATION", "CUT": "CUT", "SLD": "SLIDE",
               "PRD": "PRODUCTION_TASK", "QCR": "QC_RECORD", "QCE": "QC_RECORD"}
# bookkeeping keys a worker adds to its JSON; they are not records
BOOKKEEPING = {"task_id", "ids_used", "part", "step", "batch", "record_actions", "component", "eid_version_read",
               "episode_id", "reserved_ids_used", "reserved_ids_unused", "qc_evaluation_id", "handoff"}
REQUESTS = {"transcript_link_request": "Link the new records to transcript segments and map sections (Doc 11 §21.12)",
            "opportunity_link_request": "Link the developed piece to its idea (developed_asset_id, Doc 12 §22A)",
            "episode_change_request": "Change episode fields (left for the transcript acceptance decision, as in EP_0001)"}
APPLIED_REQUESTS = ("transcript_link_request", "opportunity_link_request")
BATCH_OVER = 5  # more records of one kind than this are logged as one batch entry (EP_0001 convention)


def _toolkit():
    """The toolkit's own collection list (read-only import; the toolkit is never changed)."""
    tk = workspace_root() / "toolkit"
    if str(tk) not in sys.path:
        sys.path.insert(0, str(tk))
    spec = importlib.util.spec_from_file_location("pb_toolkit_workspace", tk / "workspace.py")
    mod = importlib.util.module_from_spec(spec)
    sys.dont_write_bytecode, old = True, sys.dont_write_bytecode
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.dont_write_bytecode = old
    return mod


def _id_of(rec: dict, coll: str | None = None) -> str | None:
    if coll == "episode":
        return rec.get("episode_id")
    for k, v in rec.items():
        if k.endswith("_id") and k != "episode_id" and isinstance(v, str):
            return v
    return None


def task_dir(r: dict) -> Path:
    return Path(r["out_dir"]).parent


def reply_outputs(r: dict) -> list[Path]:
    return sorted((task_dir(r) / "IN").glob("reply_*_output.json"))


LATER_WINS = {"production_tasks"}


def _derived_fields() -> dict[str, set[str]]:
    """Collection key -> fields the console computes itself (the toolkit's spec; read-only import)."""
    tk = _toolkit()
    import spec as tk_spec  # the toolkit folder is on sys.path after _toolkit()
    coll_rec = {key: rec for key, kind, rec in tk_spec.ROOT}
    return {k: {f.name for f in tk_spec.RECORDS[coll_rec[c]][3] if f.derived}
            for k, c in tk.PROPOSAL_KEYS.items() if c in coll_rec and coll_rec[c] in tk_spec.RECORDS}


def _clear_derived(out: dict) -> list[str]:
    """A proposal may not set fields the console derives (rule 22). Agents restating a whole record copy them over
    (Dean reel 1, TSK_0109: four fix rounds on timestamp_status and sensitivity_flag_ids). They carry no content of the
    agent's, so the console blanks them, as the rule asks, instead of sending the work back. Listed for the editor."""
    try:
        derived = _derived_fields()
    except Exception:  # noqa: BLE001 - without the spec, leave it to the proposal check as before
        return []
    done = []
    for k, v in out.items():
        for x in (v if isinstance(v, list) else [v] if isinstance(v, dict) else []):
            for f in derived.get(k) or ():
                if isinstance(x, dict) and x.get(f) not in (None, []):
                    x[f] = [] if isinstance(x[f], list) else None
                    done.append(f"{next((x[i] for i in x if i.endswith('_id')), '?')}.{f}")
    return done


def combine(r: dict) -> dict:
    """One proposal from every reply of the task, in reply order. Nothing is edited: records are copied as returned."""
    keys = set(_toolkit().PROPOSAL_KEYS)
    out: dict = {"task_id": r["task_id"]}
    seen: dict[str, tuple[str, dict]] = {}
    conflicts, unknown = [], {}
    revised: dict[str, tuple[str, str]] = {}
    actions_: dict[str, dict] = {}
    gates: list[dict] = []  # QC's gate results: copied onto the asset by the console (Runbook §7, G-20), not a proposal record
    files = reply_outputs(r)
    fix_from = r.get("fix_from_reply") or 0
    for n_file, f in enumerate(files, 1):
        d = json.loads(f.read_text(encoding="utf-8"))
        if not isinstance(d, dict):
            continue
        for ra in d.get("record_actions") or []:
            if isinstance(ra, dict) and ra.get("object_id"):
                prev = actions_.get(ra["object_id"])
                if prev and prev.get("action") == "NEW" and ra.get("action") == "UPDATE":
                    # Created earlier in this same task and revised before merging: still NEW to the dossier
                    # (the later record replaces the earlier one, see _restated). An UPDATE would point at nothing.
                    continue
                actions_[ra["object_id"]] = ra
        for k, v in d.items():
            if k in BOOKKEEPING:
                continue
            if k in REQUESTS:
                if isinstance(v, dict):
                    cur = out.get(k)
                    if cur is None:
                        out[k] = json.loads(json.dumps(v))
                    else:  # requests from several replies: join their lists
                        for kk, vv in v.items():
                            if isinstance(vv, list):
                                cur.setdefault(kk, []).extend(vv)
                            elif cur.get(kk) != vv:
                                conflicts.append(f"{k}.{kk}: {f.name} differs from an earlier reply")
                continue
            if k == "gate_results" and isinstance(v, list):
                gates += [g for g in v if isinstance(g, dict)]
                continue
            if k not in keys:
                if v not in (None, [], {}) and not (fix_from and n_file < fix_from):
                    unknown[k] = unknown.get(k, 0) + (len(v) if isinstance(v, list) else 1)
                continue
            items = v if isinstance(v, list) else [v] if isinstance(v, dict) else []
            for rec in items:
                oid = _id_of(rec, k)
                if oid is None:
                    conflicts.append(f"{k}: a record in {f.name} has no ID")
                    continue
                if oid in seen and seen[oid][1] != rec and k in LATER_WINS:
                    # Doc 16: pass 2 restates the production task with its final status; the later record replaces the earlier
                    lst = out.get(k) or []
                    lst[lst.index(seen[oid][1])] = rec
                    seen[oid] = (f.name, rec)
                    continue
                if oid in seen and seen[oid][1] != rec and (_restated(seen[oid][1], rec) or (fix_from and n_file >= fix_from)):
                    # A record restated in a fix reply is Claude's correction of it, asked for by the console: it replaces
                    # the earlier one (TSK_0082: the corrected carousel was read as "two replies disagree").
                    # A multi-step task (e.g. Transcript Intelligence's final assembly) restates a record it made in an
                    # earlier step, with a higher object_version: within one task the later statement is the agent's own
                    # revision of a record not merged yet, so it replaces the earlier one. Shown to the editor as "updated".
                    lst = out.get(k) or []
                    if isinstance(v, list) and seen[oid][1] in lst:
                        lst[lst.index(seen[oid][1])] = rec
                    else:
                        out[k] = rec
                    revised[oid] = (seen[oid][0], f.name)
                    seen[oid] = (f.name, rec)
                    continue
                if oid in seen and seen[oid][1] != rec:
                    conflicts.append(f"{oid}: {f.name} differs from {seen[oid][0]}")
                    continue
                if oid not in seen:
                    seen[oid] = (f.name, rec)
                    if isinstance(v, list):
                        out.setdefault(k, []).append(rec)
                    else:
                        out[k] = rec
    if actions_:
        out["record_actions"] = list(actions_.values())
    cleared = _clear_derived(out)
    return {"proposal": out, "derived_cleared": cleared, "conflicts": conflicts, "unknown": unknown, "files": [f.name for f in files], "gate_results": gates,
            "records": [{"object_id": oid, "object_type": PREFIX_TYPE.get(oid.split("_")[0], oid.split("_")[0]), "from": src,
                         "action": (actions_.get(oid) or {}).get("action"),
                         **({"revised_from": revised[oid][0]} if oid in revised else {})} for oid, (src, _) in seen.items()]}


def _restated(earlier: dict, later: dict) -> bool:
    """The same record, restated later in the same task with a higher object_version."""
    a, b = earlier.get("object_version"), later.get("object_version")
    return isinstance(a, int) and isinstance(b, int) and b > a


def _merge_run(ep: str, r: dict, p: dict) -> dict:
    """The editor's run must exist, belong to this episode, and have all its replies in."""
    if not r or r["episode_id"] != ep:
        raise actions.ActionError("There is no such task run for this episode.")
    if r["status"] != "replied":
        raise actions.ActionError(f"{r.get('task_id') or 'This task'} is not ready to merge: {runner.STATUS_WORDS.get(r['status'], r['status'])}.")
    return r


def proposal_check(ep: str, prop_path: Path, component: str, out_dir: Path) -> dict:
    res = actions._run([actions._tk("validate_eid.py"), str(store.current_eid_path(ep)), "--config", str(store.config_path(ep)),
                        "--proposal", str(prop_path), "--source-agent", component,
                        "--json", str(out_dir / "proposal.json"), "--report", str(out_dir / "proposal.md")])
    if not (out_dir / "proposal.json").exists():
        raise actions.ActionError("The proposal check did not produce a report:\n" + res["output"])
    rep = json.loads((out_dir / "proposal.json").read_text(encoding="utf-8"))
    rules = {}
    for n in ("22", "28", "44"):
        st = rep["rule_status"].get(n) or rep["rule_status"].get(int(n)) or {}
        found = [e for k in ("base_errors", "prototype_errors", "errors") for e in rep.get(k, []) if str(e.get("rule")) == n]
        rules[n] = {"status": st.get("status", "NOT_RUN"), "findings": found}
    return {"rules": rules, "ok": all(v["status"] in ("PASS", "NOT_APPLICABLE") and not v["findings"] for v in rules.values()),
            "markdown": (out_dir / "proposal.md").read_text(encoding="utf-8"), "command": res["command"]}


def _find_link_target(eid: dict, coll: str, idf: str, oid: str) -> dict:
    for x in eid.get(coll) or []:
        if x.get(idf) == oid:
            return x
    raise actions.ActionError(f"The link request names {oid}, which is not in the dossier.")


def _apply_transcript_links(b, req: dict, task_id: str) -> list[str]:
    done = []
    for l in req.get("segment_links") or []:
        s = _find_link_target(b.eid, "transcript_segments", "segment_id", l.get("segment_id"))
        if l.get("based_on_object_version") not in (None, s.get("object_version")):
            raise actions.ActionError(f"Link request for {s['segment_id']} is based on v{l.get('based_on_object_version')}, "
                                      f"but the segment is v{s.get('object_version')} (rule 28). Return the work.")
        for field, key in (("sensitivity_flag_ids", "add_sensitivity_flag_ids"), ("factual_claim_ids", "add_factual_claim_ids")):
            add = [x for x in l.get(key) or [] if x not in (s.get(field) or [])]
            if add:
                b.set_field(s, s["segment_id"], "TRANSCRIPT_SEGMENT", field, (s.get(field) or []) + add)
        done.append(s["segment_id"])
    m = b.eid.get("conversation_map") or {}
    for l in req.get("map_section_links") or []:
        sec = next((x for x in m.get("sections") or [] if x.get("map_section_id") == l.get("map_section_id")), None)
        if sec is None:
            raise actions.ActionError(f"The link request names {l.get('map_section_id')}, which is not in the conversation map.")
        if l.get("based_on_object_version") not in (None, sec.get("object_version")):
            raise actions.ActionError(f"Link request for {sec['map_section_id']} is based on v{l.get('based_on_object_version')}, "
                                      f"but the section is v{sec.get('object_version')} (rule 28). Return the work.")
        add = [x for x in l.get("add_topic_ids") or [] if x not in (sec.get("topic_ids") or [])]
        if add:
            b.set_field(sec, sec["map_section_id"], "MAP_SECTION", "topic_ids", (sec.get("topic_ids") or []) + add)
        done.append(sec["map_section_id"])
    return done


def _apply_opportunity_link(b, req: dict) -> list[str]:
    o = _find_link_target(b.eid, "content_opportunities", "opportunity_id", req.get("opportunity_id"))
    if req.get("based_on_object_version") not in (None, o.get("object_version")):
        raise actions.ActionError(f"Link request for {o['opportunity_id']} is based on v{req.get('based_on_object_version')}, "
                                  f"but the idea is v{o.get('object_version')} (rule 28). Return the work.")
    fr = next((x for x in o.get("format_recommendations") or [] if x.get("format") == req.get("format")), None)
    if fr is None:
        raise actions.ActionError(f"{o['opportunity_id']} has no {req.get('format')} recommendation to link.")
    if fr.get("developed_asset_id") not in (None, req.get("set_developed_asset_id")):
        raise actions.ActionError(f"{o['opportunity_id']} {req.get('format')} is already linked to {fr['developed_asset_id']}.")
    before = fr.get("developed_asset_id")
    fr["developed_asset_id"] = req.get("set_developed_asset_id")
    b.changes.append({"object_id": o["opportunity_id"], "object_type": "CONTENT_OPPORTUNITY",
                      "field": f"format_recommendations[{req.get('format')}].developed_asset_id", "before": before,
                      "after": fr["developed_asset_id"], "object_version": o.get("object_version")})
    return [o["opportunity_id"]]


def _stamp(b, task_id: str, actor: str):
    """Activity entries written for a merge carry the task ID and say who acted, like EP_0001's."""
    e = b.eid["activity_log"][-1]
    e["task_id"] = task_id
    e["actor"] = actor


TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?([+-]\d{2}:\d{2}|Z)$")


def future_timestamps(proposal: dict, r: dict) -> list[str]:
    """DEF-004: a record may not carry a time later than when its reply was received."""
    from datetime import datetime
    got = [x.get("at") for x in r.get("replies") or [] if x.get("at")]
    if not got:
        return []
    limit = max(datetime.fromisoformat(t) for t in got)
    out = []

    def walk(o, where):
        if isinstance(o, dict):
            for k, v in o.items():
                walk(v, f"{where}.{k}" if where else k)
        elif isinstance(o, list):
            for i, v in enumerate(o):
                rid = next((v.get(k) for k in v if k.endswith("_id") and isinstance(v.get(k), str)), None) if isinstance(v, dict) else None
                walk(v, f"{where}[{rid or i}]")
        elif isinstance(o, str) and TS_RE.match(o):
            try:
                t = datetime.fromisoformat(o.replace("Z", "+00:00"))
            except ValueError:
                return
            if t.tzinfo and t > limit:
                out.append(f"{where} = {o} (reply received {limit.isoformat()})")
    walk({k: v for k, v in proposal.items() if k not in BOOKKEEPING}, "")
    return out


FLAG_OK = ("APPROVED", "APPROVED_WITH_MODIFICATIONS")


def _flag_reviews_cover_pieces(b, accept: list[str], task_id: str):
    """A piece that keeps a sensitive moment needs a SENSITIVE_CONTENT approval (validator rule 17). When the editor has
    already reviewed that flag and approved it, the approval is recorded for the piece from that review, in the editor's
    name, citing the review: the editor decided the moment is fine to use (Shashank, 2026-12-09)."""
    flags = {f["flag_id"]: f for f in b.eid.get("sensitivity_flags") or []}
    for oid in accept:
        meta = actions.ASSETS.get(oid.split("_")[0])
        rec = _locate(b.eid, oid) if meta else None
        if not rec:
            continue
        for d in rec.get("flag_dispositions") or []:
            f = flags.get(d.get("flag_id")) or {}
            cur = {a["approval_id"] for a in b.eid.get("approvals") or [] if a.get("object_id") == oid
                   and a.get("object_version") == rec.get("object_version") and a.get("approval_type") == "SENSITIVE_CONTENT"}
            if d.get("status") != "RETAINED" or d.get("approval_id") in cur or f.get("review_status") not in FLAG_OK:
                continue  # an approval on an older version (e.g. before a revision) doesn't count: it is recorded again
            note = (f"Recorded from the editor's review of {f['flag_id']} ({f['review_status']}): "
                    f"\"{(f.get('review_notes') or '').strip()}\". The editor approved this moment for use; it is kept in {oid}.")
            apr = b.approval(oid, meta[2], rec.get("object_version"), "SENSITIVE_CONTENT", "APPROVED", [], note, "authorised editor")
            d["approval_id"] = apr
            b.activity("APPROVAL_GRANTED", oid, meta[2], rec.get("object_version"), None, f"{apr} (SENSITIVE_CONTENT for {f['flag_id']})",
                       f"From the editor's flag review of {f['flag_id']}", "authorised editor")
            b.decision(f"SENSITIVE_CONTENT approval for {oid}: keeps {f['flag_id']}", f"{oid}, {f['flag_id']}",
                       f"The editor approved {f['flag_id']} in flag review ({(f.get('review_notes') or '').strip()})", f"{task_id}; {apr}")


QC_GATES = ("MISREPRESENTATION", "CLAIM_UNRESOLVED", "CLAIM_UNREGISTERED", "ATTRIBUTION_MISSING", "SENSITIVITY_UNRESOLVED",
            "CONTEXT_MISSING")


def _copy_qc_gates(b, r: dict, gates: list[dict], task_id: str):
    """Runbook §7: copy each QC gate result into the asset's gate_results exactly as QC gave it, for the version QC
    evaluated. Only QC's own gates; the mechanical ones stay the validator's."""
    if not gates:
        return
    oid = ((r.get("step") or {}).get("targets") or {}).get("object_id")
    if not oid:
        m = re.search(r"\b(REL|CAR|CMP|QTV)_\d{4}\b", (r.get("step") or {}).get("title") or "")
        oid = m.group(0) if m else None
    meta = actions.ASSETS.get((oid or "").split("_")[0])
    rec = _locate(b.eid, oid) if meta else None
    if not rec:
        raise actions.ActionError(f"QC returned gate results, but the piece it checked ({oid or 'unknown'}) isn't in the dossier.")
    v = rec.get("object_version")
    mine = [g for g in gates if g.get("gate_code") in QC_GATES and str(g.get("evaluated_object_version", v)) == str(v)]
    if not mine:
        return
    new = [g for g in rec.get("gate_results") or [] if not (isinstance(g, dict) and g.get("gate_code") in {x["gate_code"] for x in mine})] + mine
    b.set_field(rec, oid, meta[2], "gate_results", new)
    b.activity("OBJECT_UPDATED", oid, meta[2], v, None,
               f"gate_results: {len(mine)} QC gate result(s) copied from {task_id} (no version increment, Runbook §7)",
               f"{task_id} QC gate results", "authorised editor")


def build_merge(b, p: dict) -> str:
    r = _merge_run(b.ep, runner.get(p.get("run_id") or ""), p)
    task_id, comp = r["task_id"], r["component"]
    c = combine(r)
    if c["conflicts"]:
        raise actions.ActionError("Two replies disagree, so nothing can be merged until this is sorted out:\n- " + "\n- ".join(c["conflicts"][:20]))
    if c["unknown"]:
        raise actions.ActionError("The replies hold parts the console can't merge yet: " +
                                  ", ".join(f"{k} ({n})" for k, n in c["unknown"].items()) + ". Nothing was written. Ask Claude to add them.")
    late = future_timestamps(c["proposal"], r)
    if late:
        raise actions.ActionError("Some timestamps in the replies are later than the time the reply was received (DEF-004), so nothing "
                                  "was merged. Ask the component to correct them:\n- " + "\n- ".join(late[:20]))
    ids = [x["object_id"] for x in c["records"]]
    rejected = {k: (v or "").strip() for k, v in (p.get("reject") or {}).items()}
    if set(rejected) - set(ids):
        raise actions.ActionError("You rejected records that are not in this task's replies: " + ", ".join(sorted(set(rejected) - set(ids))))
    missing = [k for k, v in rejected.items() if not v]
    if missing:
        raise actions.ActionError("Write a reason for each record you reject: " + ", ".join(missing))
    accept = [i for i in ids if i not in rejected]
    old = json.loads(json.dumps(b.eid))
    with tempfile.TemporaryDirectory(prefix="pb_merge_") as tmp:
        tmp = Path(tmp)
        prop = tmp / f"{task_id}_proposal.json"
        prop.write_text(json.dumps(c["proposal"], ensure_ascii=False, indent=1), encoding="utf-8")
        chk = proposal_check(b.ep, prop, comp, tmp)
        b.extra = {"proposal_check": chk, "combined": c, "run_id": r["run_id"], "task_id": task_id}
        if not chk["ok"]:
            raise actions.ActionError("The proposal check found problems (rules 22, 28 or 44), so it can't be merged. "
                                      "Return the work as a revision:\n" + "\n".join(
                                          f"- rule {n}: {v['status']}" + "".join(f"; {e.get('object')}: {e.get('message')}" for e in v["findings"][:5])
                                          for n, v in chk["rules"].items()))
        cur = tmp / "current.json"
        cur.write_text(json.dumps(b.eid, ensure_ascii=False), encoding="utf-8")
        cand = tmp / "merged.json"
        if accept:
            mr = actions._run([actions._tk("workspace.py"), "merge", str(cur), str(prop), "--accept", ",".join(accept), "--out", str(cand)])
            if mr["exit_code"] != 0 or "Not merged" in mr["output"]:
                raise actions.ActionError("workspace.py merge refused part of the proposal, so nothing was merged:\n" + mr["output"][-1500:])
            merged = json.loads(cand.read_text(encoding="utf-8"))
        else:
            merged = json.loads(json.dumps(b.eid))
    merged["eid_version"] = old["eid_version"]  # actions._build sets the new number once
    b.eid = merged
    b.extra["merge_output"] = re.sub(r"\S*pb_merge_[^/\s]*/merged\.json", "the candidate", mr["output"]) if accept else "No records accepted."
    actor = f"Operator Console (Orchestration Layer), confirmed by {actions.EDITOR}"

    # object_version: the component proposes an UPDATE on the version it read; the operator increments at synchronisation (Doc 08 §10.3)
    by_kind: dict[str, list] = {}
    for oid in accept:
        pre = oid.split("_")[0]
        new_rec = _locate(b.eid, oid)
        old_rec = _locate(old, oid)
        kind = "UPDATE" if old_rec else "NEW"
        if kind == "UPDATE" and new_rec is not None and new_rec.get("object_version") == old_rec.get("object_version"):
            new_rec["object_version"] = (old_rec.get("object_version") or 0) + 1
            if pre == "CLM" and new_rec.get("verified_claim_version") == old_rec.get("object_version"):
                # The fact-check is what makes this new version, so its result applies to it. Without this the check
                # pointed at the version before, counted as out of date, and the same claim was checked again and again.
                new_rec["verified_claim_version"] = new_rec["object_version"]
        b.changes.append({"object_id": oid, "object_type": PREFIX_TYPE.get(pre, pre),
                          "field": "(new record)" if kind == "NEW" else "(updated record)", "before": None,
                          "after": f"{kind} v{new_rec.get('object_version') if new_rec else '?'}",
                          "object_version": new_rec.get("object_version") if new_rec else None})
        by_kind.setdefault((kind, pre), []).append((oid, new_rec.get("object_version") if new_rec else None))

    b.activity("HANDOFF_RECORDED", (b.eid.get("episode") or {}).get("episode_id"), "EPISODE", None, None,
               f"{len(c['files'])} reply file(s): {', '.join(c['files'])}", f"{task_id} {comp} handoff received", "authorised editor")
    _stamp(b, task_id, actor)
    for (kind, pre), recs in by_kind.items():
        act = "OBJECT_CREATED" if kind == "NEW" else "OBJECT_UPDATED"
        if len(recs) > BATCH_OVER:
            b.activity(act, recs[0][0], PREFIX_TYPE.get(pre, pre), recs[0][1], None, None,
                       f"Accepted from {task_id}: {len(recs)} {PREFIX_TYPE.get(pre, pre).lower().replace('_', ' ')} records "
                       f"{recs[0][0]}–{recs[-1][0]} in one batch", "authorised editor")
            _stamp(b, task_id, actor)
        else:
            for oid, ver in recs:
                b.activity(act, oid, PREFIX_TYPE.get(pre, pre), ver, None, None, f"Accepted from {task_id}", "authorised editor")
                _stamp(b, task_id, actor)
    for oid, why in rejected.items():
        b.activity("UPDATE_REJECTED", oid, PREFIX_TYPE.get(oid.split("_")[0], ""), None, None, None, why, "authorised editor")
        _stamp(b, task_id, actor)

    _flag_reviews_cover_pieces(b, accept, task_id)
    _copy_qc_gates(b, r, c.get("gate_results") or [], task_id)

    # link requests, only those the editor ticked
    applied, left = [], []
    for k, label in REQUESTS.items():
        req = c["proposal"].get(k)
        if not req:
            continue
        if k in APPLIED_REQUESTS and k in (p.get("apply_requests") or []):
            touched = _apply_transcript_links(b, req, task_id) if k == "transcript_link_request" else _apply_opportunity_link(b, req)
            b.activity("OBJECT_UPDATED", touched[0] if touched else "", PREFIX_TYPE.get((touched or ["_"])[0].split("_")[0], ""), None, None,
                       f"{k} applied to {len(touched)} record(s) (no version increment for link fields, G-24 convention)",
                       f"{task_id}: {label}", "authorised editor")
            _stamp(b, task_id, f"{actions.EDITOR} as human editor via Operator Console")
            applied.append(k)
        else:
            left.append(k)
    b.extra.update(applied=applied, left=left)

    # Orchestration status write after registration (Doc 04 §2.6)
    ep_rec = b.eid.get("episode") or {}
    if comp == "Input Manager" and ep_rec.get("processing_status") is None and "EP_" in " ".join(accept):
        ep_rec["processing_status"] = "INGESTED"
        b.changes.append({"object_id": ep_rec["episode_id"], "object_type": "EPISODE", "field": "processing_status",
                          "before": None, "after": "INGESTED", "object_version": ep_rec.get("object_version")})
        b.activity("STATUS_CHANGED_BY_RULE", ep_rec["episode_id"], "EPISODE", ep_rec.get("object_version"), "processing_status: null",
                   "processing_status: INGESTED", "Source material registered (Doc 04 §2.6: processing_status set by the Orchestration Layer)",
                   "Orchestration Layer")
        _stamp(b, task_id, actor)

    summary = (f"Merge {task_id} {comp}: {len(accept)} record(s) accepted" + (f", {len(rejected)} rejected" if rejected else "") +
               (f"; applied {', '.join(applied)}" if applied else "") + (f"; left for later: {', '.join(left)}" if left else ""))
    b.decision(summary, ", ".join(accept[:12]) + (" …" if len(accept) > 12 else ""),
               (p.get("reason") or "").strip() or f"Proposal check rules 22/28/44 PASS; editor reviewed the handoff",
               f"{task_id}; {', '.join(c['files'])}")
    return summary


def _locate(eid: dict, oid: str) -> dict | None:
    if (eid.get("episode") or {}).get("episode_id") == oid:
        return eid["episode"]
    m = eid.get("conversation_map") or {}
    if m.get("conversation_map_id") == oid:
        return m
    for k, v in eid.items():
        if isinstance(v, list):
            for x in v:
                if isinstance(x, dict) and _id_of(x) == oid:
                    return x
    return None


def after_confirm(ep: str, params: dict, b, ver: int) -> list[dict]:
    """Inside the write lock, before the checkpoint: close the task's reservations and write its folder records."""
    r = runner.get(params["run_id"])
    steps = []
    lib = library()
    eid = store.load_eid(ep)
    present = set()
    _collect_ids(eid, present)
    last_used = {}
    for pre, rng in (r.get("reservations") or {}).items():
        a, z = rng.split("–")
        lo, hi = int(a.split("_")[1]), int(z.split("_")[1])
        used = sorted(int(i.split("_")[1]) for i in present if i.startswith(pre + "_") and lo <= int(i.split("_")[1]) <= hi)
        last = r["task_id"] if pre == "TSK" else (f"{pre}_{used[-1]:04d}" if used else "none")
        last_used[pre] = last
        res = actions._run([actions._tk("workspace.py"), "close", str(lib), "--task", r["task_id"], "--prefix", pre, "--last", last])
        steps.append({"step": f"close {r['task_id']} {pre}", "ok": res["exit_code"] == 0, **res})
    td = task_dir(r)
    ex = getattr(b, "extra", {})
    c = ex.get("combined") or combine(r)
    if len(c["files"]) > 1:
        (td / "IN" / "combined_proposal.json").write_text(json.dumps(c["proposal"], ensure_ascii=False, indent=1), encoding="utf-8")
    chk = ex.get("proposal_check")
    if chk:
        (td / f"{r['task_id']}_proposal_report.md").write_text(chk["markdown"], encoding="utf-8")
    rep = store.run_validator(ep)["report"]
    counts = actions._counts(rep)
    rej = params.get("reject") or {}
    sync = [f"# SYNC — {r['task_id']} · {r['component']} · {ep}",
            f"- Transfer: {r['task_id']}-OUT · run in the Operator Console as a worker session (Kit F) · model {r.get('model') or 'plan default'}",
            f"- Replies received: {len(c['files'])} ({', '.join(c['files'])})" + ("; any stale: yes" if any(x.get('stale') for x in r.get('replies', [])) else ", none stale"),
            "- Proposal check: rules 22 / 28 / 44 → " + (" / ".join(chk["rules"][n]["status"] for n in ("22", "28", "44")) if chk else "not run"),
            f"- Decision (editor in the Operator Console, {actions.EDITOR}): " + ("ACCEPTED IN FULL" if not rej else "ACCEPTED IN PART"),
            f"- Accepted records: {len(c['records']) - len(rej)}",
            "- Rejected: " + ("; ".join(f"{k} ({v})" for k, v in rej.items()) if rej else "none"),
            "- Requests applied: " + (", ".join(ex.get("applied") or []) or "none") + " · left for later: " + (", ".join(ex.get("left") or []) or "none"),
            f"- Validation of the new EID: base {counts['base_errors']} · prototype {counts['prototype_errors']} · cross-record {counts['errors']} · "
            f"warnings {counts['warnings']} · unresolved {counts['unresolved']}",
            "- Reservations closed: " + ", ".join(f"{k} last {v}" for k, v in last_used.items()),
            f"- Usage: {r['usage']['calls']} call(s) to Claude; {r['usage']['input_tokens'] + r['usage']['cache_creation_input_tokens'] + r['usage']['cache_read_input_tokens']} tokens read, {r['usage']['output_tokens']} written",
            f"- Result: EID v{ver:04d}"]
    (td / "SYNC.md").write_text("\n".join(sync) + "\n", encoding="utf-8")
    steps.append({"step": "task folder: SYNC.md, proposal report", "ok": True, "output": f"{td.name}/SYNC.md"})
    runner.mark_merged(r["run_id"], ver)
    return steps


def _collect_ids(x, out: set):
    if isinstance(x, dict):
        for v in x.values():
            _collect_ids(v, out)
    elif isinstance(x, list):
        for v in x:
            _collect_ids(v, out)
    elif isinstance(x, str) and re.fullmatch(r"[A-Z]{2,4}_\d{4}", x):
        out.add(x)


def info(ep: str, run_id: str) -> dict:
    """What the editor needs before choosing: records, requests, and whether a versioning convention must be chosen first."""
    r = _merge_run(ep, runner.get(run_id), {})
    c = combine(r)
    reqs = []
    for k, label in REQUESTS.items():
        v = c["proposal"].get(k)
        if v:
            n = sum(len(x) for x in v.values() if isinstance(x, list)) or 1
            reqs.append({"key": k, "label": label, "items": n, "can_apply": k in APPLIED_REQUESTS})
    return {"run_id": run_id, "task_id": r["task_id"], "component": r["component"], "files": c["files"],
            "records": c["records"], "conflicts": c["conflicts"], "unknown": c["unknown"], "requests": reqs,
            "convention": actions.convention_of(ep)}

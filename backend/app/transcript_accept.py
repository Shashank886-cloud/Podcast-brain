"""Accept the working transcript and confirm the speakers (Doc 04 human gate; EP_0001 v0004 as the model).

One editor action, through the usual preview → confirm write sequence:
  * the chosen transcript version goes DRAFT → APPROVED;
  * the Transcript Intelligence episode change request is applied if the editor ticks it
    (speaker_ids, current_transcript_version_id, original_language, languages_present);
  * each speaker the editor names gets display_name, identification_status IDENTIFIED and HUMAN_VERIFIED provenance.

Versioning follows the episode's convention (G-24): a status change (version_status) and link fields
(speaker_ids, current_transcript_version_id) do not raise object_version; content changes do
(a speaker's name and identification; the episode's languages).
"""
from __future__ import annotations

import json

from . import actions, store
from .actions import ActionError, Builder

LINK_FIELDS = {"speaker_ids", "current_transcript_version_id"}


def change_request(ep: str, trv_id: str | None = None) -> dict | None:
    """The newest episode change request from a Transcript Intelligence task of this episode, as the worker sent it."""
    base = store.episode_dir(ep) / "Component Outputs" / "Transcript Intelligence"
    found = None
    for f in sorted(base.glob("TSK_*/IN/*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        req = d.get("episode_change_request") if isinstance(d, dict) else None
        if isinstance(req, dict) and req.get("episode_id") == ep:
            prop = req.get("proposed") or {}
            if trv_id and prop.get("current_transcript_version_id") not in (None, trv_id):
                continue
            found = {**req, "source": str(f.relative_to(store.episode_dir(ep)))}
    return found


def info(ep: str) -> dict:
    eid = store.load_eid(ep)
    drafts = [t for t in eid.get("transcript_versions") or [] if t.get("version_status") == "DRAFT"]
    segs = eid.get("transcript_segments") or []
    speech = [s for s in segs if s.get("segment_type") in (None, "SPEECH")]
    return {
        "drafts": [{"transcript_version_id": t["transcript_version_id"], "object_version": t.get("object_version"),
                    "segments": len(t.get("segment_membership") or []), "change_summary": t.get("change_summary"),
                    "created_by": t.get("created_by")} for t in drafts],
        "speakers": [{"speaker_id": s["speaker_id"], "display_name": s.get("display_name"), "speaker_role": s.get("speaker_role"),
                      "identification_status": s.get("identification_status"), "notes": s.get("notes")} for s in eid.get("speakers") or []],
        "unattributed_speech_segments": sum(1 for s in speech if not s.get("speaker_id")),
        "change_request": change_request(ep, drafts[0]["transcript_version_id"] if drafts else None),
        "episode": {k: (eid.get("episode") or {}).get(k) for k in ("speaker_ids", "current_transcript_version_id", "original_language",
                                                                    "languages_present", "object_version")},
    }


def build_transcript_acceptance(b: Builder, p: dict) -> str:
    trv_id = p.get("transcript_version_id") or ""
    trv = b.find("transcript_versions", "transcript_version_id", trv_id)
    if trv.get("version_status") != "DRAFT":
        raise ActionError(f"{trv_id} is {trv.get('version_status')}, not DRAFT, so there is nothing to accept.")
    why = (p.get("reason") or "").strip()
    if not why:
        raise ActionError("Say briefly why you accept this transcript (for example: read through, matches the supplied file). It goes into the decision log.")
    lines = []

    # 1. transcript version: a workflow-status change, no version increment (G-24)
    v = trv.get("object_version")
    b.set_field(trv, trv_id, "TRANSCRIPT_VERSION", "version_status", "APPROVED")
    b.activity("OBJECT_UPDATED", trv_id, "TRANSCRIPT_VERSION", v, "version_status DRAFT",
               "version_status APPROVED (no version increment, G-24 convention)",
               "Editor accepted the working transcript (Doc 10 operator acceptance)", "authorised editor")
    b.decision(f"Accept {trv_id} as the working transcript (APPROVED)", f"{trv_id}, {b.ep}", why, "Doc 04 human gate")
    lines.append(f"{trv_id} accepted")

    # 2. the episode change request, only if ticked; fields copied exactly as the worker proposed them
    ep_rec = b.eid["episode"]
    if p.get("apply_change_request"):
        req = change_request(b.ep, trv_id)
        if not req:
            raise ActionError("No episode change request was found in the transcript task's replies.")
        if req.get("based_on_object_version") not in (None, ep_rec.get("object_version")):
            raise ActionError(f"The change request is based on episode v{req.get('based_on_object_version')}, but the episode is "
                              f"v{ep_rec.get('object_version')} (rule 28). Ask for a fresh request instead.")
        prop = req.get("proposed") or {}
        unknown = [k for k in prop if k not in ep_rec]
        if unknown:
            raise ActionError("The change request names fields the episode record does not have: " + ", ".join(unknown))
        changed = [k for k, val in prop.items() if ep_rec.get(k) != val]
        before = {k: ep_rec.get(k) for k in changed}
        for k in changed:
            b.set_field(ep_rec, b.ep, "EPISODE", k, prop[k])
        content = [k for k in changed if k not in LINK_FIELDS]
        if content:
            ep_rec["object_version"] = (ep_rec.get("object_version") or 0) + 1
        if changed:
            ep_rec["updated_at"] = b.t
            b.activity("OBJECT_UPDATED", b.ep, "EPISODE", ep_rec.get("object_version"),
                       "; ".join(f"{k} {json.dumps(v, ensure_ascii=False)}" for k, v in before.items()),
                       "; ".join(f"{k} {json.dumps(prop[k], ensure_ascii=False)}" for k in changed) +
                       ("" if content else " (link fields only: no version increment, G-24 convention)"),
                       f"Episode change request from Transcript Intelligence applied ({req['source']})", "authorised editor")
            lines.append("episode change request applied")

    # 3. speakers the editor names
    named = []
    for s in p.get("speakers") or []:
        sid, name = s.get("speaker_id"), (s.get("display_name") or "").strip()
        if not name:
            continue
        _name_speaker(b, b.find("speakers", "speaker_id", sid), name, s.get("source"), "Editor identified the speaker")
        lines.append(f"{sid} = {name}")
        named.append({"speaker_id": sid, "display_name": name})
    if named:
        b.decision("Speakers identified: " + "; ".join(f"{s['speaker_id']} = {s['display_name']}" for s in named),
                   ", ".join(s["speaker_id"] for s in named), (p.get("speaker_note") or "").strip() or "Named by the editor", "Doc 10")
    return "Transcript acceptance: " + "; ".join(lines)


def _name_speaker(b: Builder, rec: dict, name: str, source: str | None, why: str):
    """display_name + IDENTIFIED + HUMAN_VERIFIED provenance; a content change, so object_version goes up (G-24)."""
    sid = rec["speaker_id"]
    prev = f"{rec.get('display_name')} / {rec.get('identification_status')}"
    b.set_field(rec, sid, "SPEAKER", "display_name", name)
    b.set_field(rec, sid, "SPEAKER", "identification_status", "IDENTIFIED")
    prov = dict(rec.get("provenance") or {})
    said = (source or "").strip() or f"{actions.EDITOR} in the Operator Console"
    prov.update(provenance_type="HUMAN_VERIFIED", created_by=f"{actions.EDITOR} (human editor)", created_at=b.t,
                source_reference=said, verification_reference=f"Human Decisions and Approvals/decision_log.md {b.t[:16]}",
                notes="Speaker distinction, role and language patterns from Transcript Intelligence confirmed; name and identity supplied by the editor.")
    b.set_field(rec, sid, "SPEAKER", "provenance", prov)
    rec["object_version"] = (rec.get("object_version") or 0) + 1
    b.activity("OBJECT_UPDATED", sid, "SPEAKER", rec["object_version"], prev, f"{name} / IDENTIFIED",
               f"{why} ({rec.get('speaker_role') or 'role not set'})", "authorised editor")


def build_speaker_names(b: Builder, p: dict) -> str:
    """Correct the names of speakers already identified (e.g. host and guest the wrong way round). Text is untouched."""
    why = (p.get("reason") or "").strip()
    if not why:
        raise ActionError("Say briefly why the names change. It goes into the decision log.")
    lines = []
    for s in p.get("speakers") or []:
        sid, name = s.get("speaker_id"), (s.get("display_name") or "").strip()
        if not name:
            raise ActionError(f"{sid} needs a name.")
        rec = b.find("speakers", "speaker_id", sid)
        if rec.get("display_name") == name:
            continue
        _name_speaker(b, rec, name, s.get("source"), "Editor corrected the speaker's name")
        lines.append(f"{sid} = {name}")
    if not lines:
        raise ActionError("Those are already the speakers' names, so nothing changes.")
    b.decision("Speaker names corrected: " + "; ".join(lines), ", ".join(l.split(" = ")[0] for l in lines), why, "Doc 10")
    return "Speaker names corrected: " + "; ".join(lines)


actions.register("transcript_acceptance", build_transcript_acceptance)
actions.register("speaker_names", build_speaker_names)


# ---------------------------------------------------------------- Simple mode: one plain question, one click

def who_is_talking(ep: str) -> list[dict]:
    """The speakers Claude found, with a short example of what each says, and Claude's guess at which is the host."""
    eid = store.load_eid(ep)
    segs = [s for s in eid.get("transcript_segments") or [] if s.get("segment_type") in (None, "SPEECH")]
    out = []
    for sp in eid.get("speakers") or []:
        mine = [s for s in segs if s.get("speaker_id") == sp["speaker_id"]]
        # a line long enough to recognise the voice, from after the intro
        sample = next((s["original_text"] for s in mine[len(mine) // 4:] if len(s.get("original_text") or "") > 60), None) \
            or (mine[0]["original_text"] if mine else "")
        out.append({"speaker_id": sp["speaker_id"], "label": sp.get("display_name") or sp["speaker_id"],
                    "role": sp.get("speaker_role"), "parts": len(mine), "sample": (sample or "")[:220],
                    "identified": sp.get("identification_status") == "IDENTIFIED"})
    # The editor's rule: the voice asking most of the questions is the host; the one answering is the guest.
    # Count questions per voice; guess only when that count and Claude's role agree, otherwise ask the editor.
    for s in out:
        s["questions"] = sum(1 for g in segs if g.get("speaker_id") == s["speaker_id"] and _is_question(g.get("original_text")))
    hosts = [s for s in out if s["role"] == "HOST"]
    asker = None
    if len(out) == 2:
        share = {s["speaker_id"]: s["questions"] / max(1, s["parts"]) for s in out}
        a, b = sorted(out, key=lambda s: -share[s["speaker_id"]])
        if a["questions"] >= 3 and share[a["speaker_id"]] >= 2 * share[b["speaker_id"]]:
            asker = a["speaker_id"]
    claude = hosts[0]["speaker_id"] if len(hosts) == 1 else None
    guess = asker if asker and (claude in (None, asker)) else None
    for s in out:
        s["claude_thinks"] = None if guess is None else ("host" if s["speaker_id"] == guess else "guest")
    return out


QUESTION_START = ("what", "why", "how", "when", "where", "who", "which", "do you", "did you", "can you", "could you",
                  "would you", "is it", "are you", "have you", "tell us", "tell me")


def _is_question(text: str | None) -> bool:
    t = (text or "").strip().lower()
    tag = t.endswith(("right?", "you know?", "isn't it?", "no?", "yeah?", "okay?"))  # a tag in an answer, not a question
    return (t.endswith("?") and not tag) or t.startswith(QUESTION_START)


def accept_simple(ep: str, guest: str, host_speaker_id: str) -> dict:
    """Accept the draft transcript with the host (from Settings) and the guest named, through the usual preview → confirm.
    Only for the plain case: one draft and exactly two speakers. Anything else goes to the full form."""
    from .engine import settings as cfg
    guest = guest.strip()
    if not guest:
        raise ActionError("Type the guest's name first.")
    cfg.save({"people": {"episodes": {ep: {"guest": guest}}}})
    host = cfg.people_for(ep)["host"]
    i = info(ep)
    if len(i["drafts"]) != 1:
        raise ActionError("There isn't exactly one transcript waiting, so use the full form in Expert mode.")
    spk = i["speakers"]
    if len(spk) != 2 or host_speaker_id not in [s["speaker_id"] for s in spk]:
        raise ActionError(f"Claude found {len(spk)} speakers, not 2, so use the full form in Expert mode to name them.")
    guest_id = next(s["speaker_id"] for s in spk if s["speaker_id"] != host_speaker_id)
    trv = i["drafts"][0]["transcript_version_id"]
    params = {"transcript_version_id": trv, "apply_change_request": bool(i["change_request"]),
              "reason": f"Accepted in Simple mode; the editor confirmed who is speaking ({host} hosts, {guest} is the guest).",
              "speakers": [{"speaker_id": host_speaker_id, "display_name": host,
                            "source": f"{actions.EDITOR} in the Operator Console: {host} hosts every episode"},
                           {"speaker_id": guest_id, "display_name": guest,
                            "source": f"{actions.EDITOR} in the Operator Console: guest of {ep}"}],
              "speaker_note": f"Host {host} is fixed for the podcast; guest typed by the editor."}
    pv = actions.preview(ep, "transcript_acceptance", params)
    if not pv["can_confirm"]:
        raise ActionError("The checks found a problem with the transcript, so nothing was changed. Open it in Expert mode to see why.")
    out = actions.confirm(ep, pv["preview_id"])
    if not out.get("ok"):
        raise ActionError(f"Saving didn't work: {out.get('message') or 'unknown problem'}. Nothing was changed.")
    return {"ok": True, "host": host, "guest": guest, "new_eid_version": out.get("new_eid_version")}


def swap_simple(ep: str, expect: dict | None = None) -> dict:
    """Simple mode: the two named speakers are the wrong way round. Swap their names (nothing else changes).
    expect = the names the editor's page showed; if they changed since (another swap), nothing happens."""
    spk = info(ep)["speakers"]
    if len(spk) != 2 or not all(s["identification_status"] == "IDENTIFIED" for s in spk):
        raise ActionError("Swapping works when there are exactly two named speakers. Use Expert mode to fix the names.")
    if not isinstance(expect, dict) or {s["speaker_id"]: s["display_name"] for s in spk} != expect:
        raise ActionError("The names changed since this page was opened, so nothing was swapped. Refresh the page to see them now.")
    a, b_ = spk
    params = {"reason": f"Simple mode: the editor saw that {a['display_name']} and {b_['display_name']} were the wrong way round.",
              "speakers": [{"speaker_id": a["speaker_id"], "display_name": b_["display_name"]},
                           {"speaker_id": b_["speaker_id"], "display_name": a["display_name"]}]}
    pv = actions.preview(ep, "speaker_names", params)
    if not pv["can_confirm"]:
        raise ActionError("The checks found a problem, so nothing was changed. Open it in Expert mode to see why.")
    out = actions.confirm(ep, pv["preview_id"])
    if not out.get("ok"):
        raise ActionError(f"Saving didn't work: {out.get('message') or 'unknown problem'}. Nothing was changed.")
    return {"ok": True, "speakers": {s["speaker_id"]: s["display_name"] for s in params["speakers"]}}

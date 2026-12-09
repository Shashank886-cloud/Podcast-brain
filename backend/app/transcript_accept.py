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
    for s in p.get("speakers") or []:
        sid, name = s.get("speaker_id"), (s.get("display_name") or "").strip()
        if not name:
            continue
        rec = b.find("speakers", "speaker_id", sid)
        prev = f"{rec.get('display_name')} / {rec.get('identification_status')}"
        b.set_field(rec, sid, "SPEAKER", "display_name", name)
        b.set_field(rec, sid, "SPEAKER", "identification_status", "IDENTIFIED")
        prov = dict(rec.get("provenance") or {})
        said = (s.get("source") or "").strip() or f"{actions.EDITOR} in the Operator Console"
        prov.update(provenance_type="HUMAN_VERIFIED", created_by=f"{actions.EDITOR} (human editor)", created_at=b.t,
                    source_reference=said, verification_reference=f"Human Decisions and Approvals/decision_log.md {b.t[:16]}",
                    notes="Speaker distinction, role and language patterns from Transcript Intelligence confirmed; name and identity supplied by the editor.")
        b.set_field(rec, sid, "SPEAKER", "provenance", prov)
        rec["object_version"] = (rec.get("object_version") or 0) + 1
        b.activity("OBJECT_UPDATED", sid, "SPEAKER", rec["object_version"], prev, f"{name} / IDENTIFIED",
                   f"Editor identified the speaker ({rec.get('speaker_role') or 'role not set'})", "authorised editor")
        lines.append(f"{sid} = {name}")
    named = [s for s in p.get("speakers") or [] if (s.get("display_name") or "").strip()]
    if named:
        b.decision("Speakers identified: " + "; ".join(f"{s['speaker_id']} = {s['display_name'].strip()}" for s in named),
                   ", ".join(s["speaker_id"] for s in named), (p.get("speaker_note") or "").strip() or "Named by the editor", "Doc 10")
    return "Transcript acceptance: " + "; ".join(lines)


actions.register("transcript_acceptance", build_transcript_acceptance)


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
    hosts = [s for s in out if s["role"] == "HOST"]
    guess = hosts[0]["speaker_id"] if len(hosts) == 1 else None
    for s in out:
        s["claude_thinks"] = None if guess is None else ("host" if s["speaker_id"] == guess else "guest")
    return out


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

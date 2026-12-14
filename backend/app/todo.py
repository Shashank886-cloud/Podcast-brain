"""The to-do list for Simple mode: what is waiting on a person, in plain sentences.

Read-only. It re-words what the decisions inbox and the pipeline already say, so a
team member who has never seen the dossier can act on it. Every job keeps the codes
and rules it came from under `details`, for Expert mode.
"""
from __future__ import annotations

import re

from . import approved, change_request, derive, media, store, timing
from .engine import auto, plan, runner

PIECE = {"REL": "Reel", "CAR": "Carousel", "CMP": "Compilation", "QTV": "Quote card"}
FLAG_TEXT = {
    "PERSONAL_PRIVATE_INFORMATION": "private family details",
    "NAMED_THIRD_PARTY": "a named person who isn't on the show",
    "MEDICAL_HEALTH": "health advice",
    "MENTAL_HEALTH": "mental health",
    "POTENTIALLY_DEFAMATORY": "something that could harm someone's reputation",
    "UNVERIFIED_SERIOUS_ALLEGATION": "a serious accusation that hasn't been checked",
    "FINANCIAL_ADVICE": "money advice",
}
APPROVAL_WORDS = {"PRODUCTION": "making", "PUBLICATION": "posting", "EDITORIAL": "use"}
APPROVAL_BUTTON = {"PRODUCTION": "OK to make", "PUBLICATION": "OK to post", "EDITORIAL": "Approve"}
DONE_TEXT = {
    "REGISTRATION": "Episode files registered",
    "TRANSCRIPT": "Transcript written and accepted",
    "DISCOVERY": "Post ideas found",
    "SHORTLIST": "Ideas picked for making",
    "DEVELOPMENT": "Pieces written",
    "VERIFICATION": "Every claim in your pieces fact-checked",
    "QC": "Pieces quality-checked",
    "REVISION": "Pieces fixed and checked again",
    "ACCEPTANCE": "Pieces accepted",
    "PRODUCTION": "Video files made",
    "DISTRIBUTION": "Posts written",
    "PUBLICATION": "Cleared for posting",
}
WORDS = [(r"Pre-production QC", "The check before cutting"), (r"Post-production QC", "The check of the finished video"),
         (r"\bQC\b", "the check"), (r"returned REVISION_REQUIRED", "asked for changes"),
         (r"returned HUMAN_REVIEW_REQUIRED", "needs your decision"), (r"returned FAIL\b", "failed"),
         (r"\b[A-Z]+(?:_[A-Z]+)+\b", "")]


def plain_words(text: str) -> str:
    """No record codes or status words in what Simple mode shows (Shashank, 2026-12-11)."""
    for a, b in WORDS:
        text = re.sub(a, b, text)
    return re.sub(r"\s{2,}", " ", text).strip()


STEP_WORDS = {  # what a run is doing, by engine step kind
    "IM": "filing the episode's files",
    "TI": "reading the transcript and working out who is speaking",
    "DISCOVERY": "looking for post ideas in the conversation",
    "CLAIM_SWEEP": "finding the facts people state",
    "VERIFY": "fact-checking",
    "DEVELOP": "writing the pieces",
    "QC": "quality-checking the pieces",
    "REVISION": "fixing the pieces",
}
ID_RE = re.compile(r"\b(?:REL|CAR|CMP|QTV)_\d{4}\b")


def _first_sentence(text: str | None, limit: int = 200) -> str:
    t = (text or "").strip()
    m = re.match(r"(.+?[.!?])(\s|$)", t)
    t = m.group(1) if m else t
    return t if len(t) <= limit else t[: limit - 1].rstrip() + "…"


class Namer:
    """Plain names for pieces and people: 'Reel 1', 'Ritu Agarwal'."""

    def __init__(self, eid: dict):
        self.people = {s["speaker_id"]: s.get("display_name") or "the speaker" for s in eid.get("speakers") or []}
        self.records: dict[str, dict] = {}
        self.names: dict[str, str] = {}
        for coll, idf, _ in derive.ASSET_COLLECTIONS:
            for n, r in enumerate(eid.get(coll) or [], 1):
                oid = r[idf]
                self.records[oid] = r
                self.names[oid] = f"{PIECE[oid[:3]]}{' version' if oid.startswith('QTV') else ''} {n}"
        self.times = timing.timings(eid)

    def piece(self, oid: str) -> str:
        return self.names.get(oid, oid)

    def title(self, oid: str) -> str | None:
        return (self.records.get(oid) or {}).get("working_title")

    def when(self, oid: str) -> str | None:
        t = self.times.get(oid) or {}
        rs = t.get("ranges") or []
        if not rs:
            return None
        first, last = rs[0], rs[-1]
        return timing.range_text({**first, "end_ms": last.get("end_ms"), "end_guessed": last.get("end_guessed")})

    def text(self, s: str | None) -> str:
        """Swap speaker and piece codes in free text for names."""
        s = s or ""
        for sid, name in self.people.items():
            s = s.replace(sid, name)
        s = ID_RE.sub(lambda m: self.piece(m.group(0)).lower(), s)
        s = re.sub(r"\bOPP_\d{4}'s\b", "this idea's", s)
        return re.sub(r"\bOPP_\d{4}\b", "this idea", s)


def _claude_adds_it(ep: str) -> bool:
    """Auto-run is on for this episode and allowed to merge, and hasn't stopped to ask: Claude adds its own work."""
    from .engine import auto, settings as cfg
    st = auto.state(ep)
    return bool(st.get("on") and cfg.load()["auto_run"].get("MERGE") and not st.get("waiting_for_you"))


def todo(ep: str) -> dict:
    eid = store.load_eid(ep)
    nm = Namer(eid)
    jobs: list[dict] = []

    def add(jid, tone, title, why, action, details, codes):
        same = next((j for j in jobs if j["id"] == jid), None)
        if same:  # one item per piece: several record checks on the same piece become one job
            if details and details not in same["details"]:
                same["details"] += " · " + details
            return
        jobs.append({"id": jid, "tone": tone, "title": title, "why": why, "action": action,
                     "details": details, "codes": codes})

    pipe = derive.pipeline(ep)
    stages = {s["key"]: s for s in pipe["stages"]}

    # Stuck stages first: these are red.
    tr = stages.get("TRANSCRIPT", {})
    if tr.get("status") == "BLOCKED":
        if "accept" in (tr.get("reason") or "").lower():
            add("transcript", "amber", "Accept the transcript",
                "Read it through and confirm who is speaking. Nothing else can start until it is accepted.",
                {"type": "transcript"}, tr.get("summary", ""), [])
        else:
            add("transcript", "red", "Add the transcript",
                "Nothing can start without it. Add a file or a Google Drive link, or let Podcast Brain write it from the audio.",
                {"type": "link", "to": "sources", "label": "Add transcript"}, tr.get("summary", ""), [])
    # Named speakers that go against the editor's rule (the host asks the questions): ask, don't guess.
    from . import transcript_accept
    from .engine import settings as cfg
    talk = transcript_accept.who_is_talking(ep)
    host = cfg.people_for(ep)["host"]
    if len(talk) == 2 and all(s["identified"] for s in talk):
        asker = next((s for s in talk if s["claude_thinks"] == "host"), None)
        if asker and asker["label"] != host and any(s["label"] == host for s in talk):
            other = next(s for s in talk if s is not asker)
            add("speakers", "amber", "Check who is speaking",
                f"The voice asking most of the questions is named {asker['label']}, and the one answering is named {other['label']}. "
                f"{host} hosts every episode, so the names look the wrong way round. If so, swap them.",
                {"type": "swap"}, f"{asker['speaker_id']} asks {asker['questions']} questions in {asker['parts']} parts; "
                f"{other['speaker_id']} asks {other['questions']} in {other['parts']}", [asker["speaker_id"], other["speaker_id"]])
    prod = stages.get("PRODUCTION", {})
    # A recording can be on this computer before the dossier knows about it: the Input Manager task
    # registers it. Until then, Production still says "No audio supplied", which isn't the team's job.
    recordings = [m for m in media.listing(ep)["items"]
                  if m["folder"] == "Source Media" and m["kind"] in ("video", "audio")]
    if prod.get("status") == "BLOCKED" and "audio" in (prod.get("reason") or "").lower() and recordings:
        unregistered = [m for m in recordings if not m["registered"]]
        if unregistered:
            add("register", "amber", "Let Claude file the recording",
                "Your recording is here. Claude needs to file it in the episode's records before the reels "
                "and compilations can be cut. Open Run and press Run with Claude.",
                {"type": "link", "to": "run", "label": "Open Run"},
                f"Production: {prod.get('summary')} ({prod.get('reason')}) · On this computer, not registered yet: "
                + ", ".join(m["name"] for m in unregistered), [])
    elif prod.get("status") == "BLOCKED" and "audio" in (prod.get("reason") or "").lower():
        add("audio", "red", "Add the episode audio or video",
            "The reels and compilations can't be cut until the recording is here. Drop the file in, or pick it from Google Drive.",
            {"type": "link", "to": "sources", "label": "Add recording"},
            f"Production: {prod.get('summary')} ({prod.get('reason')})", prod.get("evidence") or [])

    asked = change_request.open_for(ep, eid)
    working = [{"id": oid, "name": nm.piece(oid), "text": f"Making the changes you asked for on {nm.piece(oid).lower()}: “{t}”"}
               for oid, t in asked.items()]

    # A Claude run on this episode: say so, so a quiet to-do list doesn't look stuck.
    for r in runner.runs_for(ep):
        step = r.get("step") or {}
        what = STEP_WORDS.get(step.get("kind") or "", (step.get("title") or "the next step").rstrip(".").lower())
        if r.get("status") in ("starting", "running", "executing"):
            m = re.search(r"Message (\d+) of (\d+)", r.get("message") or "")
            progress = f" (message {m.group(1)} of {m.group(2)})" if m else ""
            working.append({"id": f"run-{r['run_id']}", "name": "Claude",
                            "text": f"Claude is {what}{progress}. You don't need to do anything yet."})
        elif r.get("status") == "replied" and _claude_adds_it(ep):
            working.append({"id": f"run-{r['run_id']}", "name": "Claude",
                            "text": f"Claude has finished {what} and is checking its work and adding it to the episode. "
                                    "You don't need to do anything."})
        elif r.get("status") == "replied" and not auto.state(ep).get("on"):
            add(f"run-{r['run_id']}", "amber", "Auto-run is paused",
                f"Claude has finished {what}. It goes into the episode by itself as soon as auto-run carries on.",
                {"type": "auto_start", "label": "Carry on"},
                f"{r.get('component')} · {r.get('task_id')} · {r.get('message') or ''}", [])
        elif r.get("status") == "replied":
            add(f"run-{r['run_id']}", "amber", "Claude's work couldn't go in by itself",
                f"Claude has finished {what}, but Podcast Brain couldn't add it to the episode by itself"
                + (", even after asking Claude to fix it" if r.get("fixes") else "") + ". "
                "Press the button and it tries again, asking Claude to fix whatever is wrong.",
                {"type": "auto_start", "label": "Try again"},
                f"{r.get('component')} · {r.get('task_id')} · {r.get('message') or ''}", [])
        elif r.get("status") == "awaiting_viewing":
            oid = (step.get("targets") or {}).get("object_id")
            add(f"run-{r['run_id']}", "amber", f"Watch {nm.piece(oid).lower() if oid else 'the'} new video",
                "Claude has cut it. Watch it on its page and say if it looks right; then it's finished.",
                {"type": "watch", "review_id": oid, "label": "Watch it"},
                f"{r.get('component')} · {r.get('task_id')} · {r.get('message') or ''}", [oid] if oid else [])
        elif r.get("status") in ("interrupted", "paused_limit", "awaiting_execution") and auto.state(ep).get("on"):
            working.append({"id": f"run-{r['run_id']}", "name": "Claude",
                            "text": f"Claude carries on with {what} by itself"
                                    + (" once your plan's limit resets." if r.get("status") == "paused_limit" else ".")
                                    + " You don't need to do anything."})
        elif r.get("status") in ("interrupted", "paused_limit", "awaiting_execution", "failed_turn", "needs_you", "no_json"):
            add(f"run-{r['run_id']}", "amber", "Auto-run is paused",
                f"Claude stopped while {what}. It carries on by itself as soon as auto-run is switched back on.",
                {"type": "auto_start", "label": "Carry on"},
                f"{r.get('component')} · {r.get('task_id')} · {r.get('message') or ''}", [])
        elif r.get("status") == "interrupted":
            add(f"run-{r['run_id']}", "amber", "Resume Claude where it stopped",
                f"Claude stopped while {what}, because the console was closed. Nothing is lost: "
                "open Run and press Resume to carry on from its last answer.",
                {"type": "link", "to": "run", "label": "Open Run"},
                f"{r.get('component')} · {r.get('task_id')} · {r.get('message') or ''}", [])
        elif r.get("status") == "paused_limit":
            when = f" It says the limit resets {r['reset_hint']}." if r.get("reset_hint") else ""
            add(f"run-{r['run_id']}", "amber", "Resume Claude after your plan's limit resets",
                f"Claude paused while {what}, because your Claude plan reached its usage limit.{when} "
                "Nothing is lost: open Run and press Resume once it has reset.",
                {"type": "link", "to": "run", "label": "Open Run"},
                f"{r.get('component')} · {r.get('task_id')} · {r.get('message') or ''}", [])
    items = [i for i in derive.inbox(ep) if not (i["kind"] == "APPROVAL" and (i["objects"] or [""])[0] in asked)]
    claims = {c["claim_id"]: c for c in eid.get("factual_claims") or []}
    flags = {f["flag_id"]: f for f in eid.get("sensitivity_flags") or []}

    picks = plan.quote_picks(ep)  # the editor's pick: once made, the quote goes to QC and its approval comes after
    quote_items = [i for i in items if i["kind"] == "APPROVAL" and (i["objects"] or [""])[0].startswith("QTV")
                   and (i["objects"] or [""])[0] not in picks]
    for i in items:
        k, objs = i["kind"], i["objects"]
        tech = f"{i['title']} · {i['reason']} · Rule: {i['rule']}"
        if k == "TRANSCRIPT" and not any(j["id"] == "transcript" for j in jobs):
            add("transcript", "amber", "Accept the transcript", "Read it through and confirm who is speaking.",
                {"type": "transcript"}, tech, objs)
        elif k == "SHORTLIST":
            n = len(objs)
            add("ideas", "amber", f"Say yes or no to {n} post idea{'s' if n != 1 else ''}",
                "Podcast Brain found these in the conversation. Pick the ones worth making, and in which format.",
                {"type": "link", "to": "opportunities", "label": "Start"}, tech, objs)
        elif k == "FLAG_REVIEW":
            f = flags.get(objs[0], {})
            what = FLAG_TEXT.get(f.get("flag_category") or "", "a sensitive moment")
            senior = i["decided_by"] == "Senior reviewer"
            add(f"flag-{objs[0]}", "red" if f.get("severity") in ("HIGH", "CRITICAL") else "amber",
                f"Check a sensitive moment: {what}",
                nm.text(_first_sentence(f.get("description"))) + (" A senior reviewer has to decide this one." if senior else ""),
                {"type": "flag", "flag_id": objs[0]}, tech, objs)
        elif k == "FACTUAL_VERIFICATION":
            c = claims.get(objs[0], {})
            who = nm.people.get(c.get("speaker_id"), "The speaker")
            ok = _first_sentence(c.get("supported_portion"), 110)
            not_ok = _first_sentence(c.get("unsupported_portion"), 110)
            why = f"{who} makes a claim that matters if it's wrong. Supported: {ok} Not supported: {not_ok}"
            if i.get("note", "").startswith("Used in"):
                why += " " + nm.text(i["note"]) + "."
            add(f"claim-{objs[0]}", "amber", "Sign off a fact-check", why,
                {"type": "link", "to": f"claims/{objs[0]}", "label": "Open the fact-check"}, tech, objs)
        elif k == "APPROVAL" and objs[0][:3] in approved.KIND_OF:
            continue  # pieces are asked for below, from one shared record of what each still needs
        elif k == "VALIDATOR_ERROR" and not i.get("note"):
            add(f"check-{objs[0]}", "red", f"A record check failed on {nm.piece(objs[0]).lower()}",
                "Something in its record doesn't add up. Ask Claude to fix it before it is made.",
                {"type": "link", "to": "validation", "label": "See the check"}, tech, objs)

    # One item per piece that has passed its quality check and still needs the editor's OK (approved.py)
    for coll, idf in approved.COLL.values():
        for rec in eid.get(coll) or []:
            oid = rec[idf]
            if oid.startswith("QTV") and not picks.get(oid):
                continue  # quote versions are picked first (below)
            need = approved.waiting_on_editor(eid, oid, ep)
            if not need:
                continue
            words = " and ".join(APPROVAL_WORDS.get(x, x.lower()) for x in need)
            title = nm.title(oid)
            outcome = approved.editorial_outcome(ep, eid, oid) or "PASS"
            check = ("Quote cards skip the quality check (your rule)." if approved.skips_qc(oid) else
                     "Its check asks you to look it over: pressing Approve confirms you're happy with it, and that what "
                     "the guest says in it is used as he said it." if outcome == "HUMAN_REVIEW_REQUIRED"
                     else "It passed its checks, with small notes." if outcome == "PASS_WITH_NOTES" else "It passed its checks.")
            why = " ".join(x for x in [f"“{title}”" if title else None, f"From {nm.when(oid)}." if nm.when(oid) else None, check] if x)
            full = len(need) == len(approved.NEEDS.get(approved.KIND_OF.get(oid[:3]), need))
            add(f"approve-{oid}", "amber", f"Approve {nm.piece(oid).lower()}" + ("" if full else f" for {words}"), why,
                {"type": "approve", "object_id": oid, "review": True,
                 "buttons": [{"kind": x, "label": APPROVAL_BUTTON.get(x, "Approve")} for x in need]},
                f"{oid} needs: {', '.join(need)}", [oid])

    if quote_items:
        ids = [q["objects"][0] for q in quote_items]
        add("quotes", "amber", f"Pick and approve the quote card ({len(ids)} versions)",
            "Podcast Brain wrote several versions of the same quote. Choose which ones go on, then approve the one to post.",
            {"type": "quote_pick", "object_ids": ids, "review_id": ids[0]},
            " · ".join(f"{q['title']}" for q in quote_items), ids)

    # The engine's problem log, summed up: none of it is the team's job, so Simple mode only counts it.
    defects = store.defect_log(ep)
    def state(d):
        disp = (d.get("disposition") or "").upper()
        return "fixed" if disp.startswith(("FIXED", "CLOSED")) else "accepted" if disp.startswith("ACCEPTED") else "open"
    states = [state(d) for d in defects]
    problems = {"total": len(defects), "fixed": states.count("fixed"), "accepted": states.count("accepted"), "open": states.count("open")}

    # Never silent: if auto-run is on but stopped and nothing above says why, say it here, in plain words, with a button
    # that tries again (Shashank, 2026-12-10: "fix this issue for good").
    st = auto.state(ep)
    from .engine import production as production_mod
    for r in runner.runs_for(ep):
        why = production_mod.refused(r)
        if why:
            oid = ((r.get("step") or {}).get("targets") or {}).get("object_id") or ""
            plain = re.sub(r"\s*\(?\b[A-Z]{2,4}_\d{3,4}\b\)?", "", re.sub(r"[`*#]", "", why)).strip()
            add(f"refused-{r['run_id']}", "amber", f"Claude found something in {nm.piece(oid).lower() if oid else 'the'} video",
                plain[:600] + " Keep it as it is, or say what to change on the piece's page.",
                {"type": "keep_cut", "run_id": r["run_id"], "review_id": oid, "label": "Keep it as it is"}, why[:300], [])

    from . import music
    reels_to_cut = [p for p in eid.get("production_tasks") or [] if p.get("target_object_type") == "REEL"
                    and p.get("production_status") in ("READY", "IN_PROGRESS", "NOT_READY")]
    if music.on() and reels_to_cut and not music.tracks():
        add("music", "amber", "Add music for the reels",
            "Reels now get soft background music. Download 3 to 5 calm instrumental tracks from Pixabay Music "
            "(pixabay.com/music, free, no credit needed) and add them here. Claude picks the best fit for each reel. "
            "Reels wait for this before they're cut.", {"type": "music_upload", "label": "Add tracks"}, "", [])

    # B-roll only the show can supply (a named person, a book): one item per reel, a drop box per moment (2026-12-14)
    from . import reel_broll
    from .engine import packages as pk
    for prd in eid.get("production_tasks") or []:
        if prd.get("target_object_type") != "REEL":
            continue
        work = pk.production_paths(ep, prd["production_task_id"])["work"]
        need = [m for m in reel_broll.view(work)["moments"] if m["kind"] == "real" and m["status"] in ("waiting", "stand-in")] \
            if (work / reel_broll.STATE).exists() else []
        if need:
            oid = prd.get("target_object_id") or ""
            add(f"broll-{prd['production_task_id']}", "amber", f"Add real footage for {nm.piece(oid).lower()}",
                "Claude found moments in this reel where real footage would help, such as a person or a book that is named. "
                "Drop a clip or a picture on each one. The reel is remade with it in a few minutes; until then "
                + ("a free photo stands in or " if any(m["status"] == "stand-in" for m in need) else "")
                + "the speaker stays on screen.",
                {"type": "broll_upload", "ep": ep, "pid": prd["production_task_id"], "review_id": oid, "moments": need},
                f"{len(need)} moment(s) in {prd['production_task_id']}", [oid])

    # A stop is shown whether auto-run is still on or turned itself off after failing (Ritu, 2026-12-11: the home page said
    # "Nothing needs you" while it had stopped). The editor pausing it clears waiting_for_you, so a pause isn't shown.
    if st.get("waiting_for_you") and not working:
        said = re.sub(r"\b(?:REL|CAR|CMP|QTV)_\d{4}\b", lambda m: nm.piece(m.group(0)), st["waiting_for_you"])
        said = re.sub(r"\bOPP_\d{4}\b", "one of your post ideas", said)
        said = re.sub(r"\s*\((?:status|rule)[^)]*\)", "", re.sub(r"\b[A-Z]{3}_\d{4}\b:?\s*", "", said)).strip()
        said = plain_words(said)
        add("auto-waiting", "amber", "Podcast Brain has stopped",
            f"It stopped at: {said[:300]} Press Try again; if it stops at the same place, Claude looks into it.",
            {"type": "auto_start", "label": "Try again"}, st["waiting_for_you"], [])

    order = {"red": 0, "amber": 1, "green": 2}
    jobs.sort(key=lambda j: order[j["tone"]])
    done = [DONE_TEXT[s["key"]] for s in pipe["stages"] if s["status"] == "DONE" and s["key"] in DONE_TEXT]
    ep_rec = eid.get("episode") or {}
    guests = [s.get("display_name") for s in eid.get("speakers") or [] if (s.get("speaker_role") or s.get("role") or "").upper() == "GUEST"]
    name = ep_rec.get("episode_title") or (f"{' and '.join(g for g in guests if g)} episode" if guests else ep)
    return {
        "episode_id": ep, "name": name,
        "counts": {"red": sum(j["tone"] == "red" for j in jobs), "amber": sum(j["tone"] == "amber" for j in jobs),
                   "done": len(done)},
        "jobs": jobs, "done": done, "working": working, "problems": problems,
    }

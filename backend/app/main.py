"""Podcast Brain Operator Console: thin FastAPI layer over the workspace and toolkit.

Only the two action routes write to the workspace, and only after a preview and an explicit confirm.
"""
from __future__ import annotations

import os
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles

from . import actions, change_request, derive, drive, search, store
from . import episodes as new_episode
from . import shared, updates
from . import activity, carousel_images, carousels, carousels_compile, clip_covers, clip_covers_earlier, clip_covers_texts, crossep, episode_delete, guest_words, media, production_replace, quote_pick, reels_cutter, review, task_detail, timing, transcribe, todo, transcript_accept
from .engine import auto as engine_auto, orchestration as engine_orch, production as engine_prod, settings as engine_settings
from .engine import dryrun as engine_dryrun, merge as engine_merge, plan as engine_plan, runner as engine_runner

actions.register("merge_task", engine_merge.build_merge, engine_merge.after_confirm)
engine_auto.resume_after_restart()
crossep.recover()
clip_covers.recover()
carousels.recover()
reels_cutter.recover()
updates.start()
shared.start()
from .config import ROOT, workspace_root

app = FastAPI(title="Podcast Brain Operator Console", docs_url="/api/docs", openapi_url="/api/openapi.json")


def _ep(ep: str) -> str:
    try:
        store.episode_dir(ep)
    except KeyError:
        raise HTTPException(404, f"No episode workspace called {ep}.")
    return ep


@app.get("/api/health")
def health():
    ws = workspace_root()
    return {"ok": ws.is_dir(), "workspace": str(ws), "editor": actions.EDITOR}


@app.get("/api/updates")
def updates_status():
    return updates.status()


@app.post("/api/updates/install")
def updates_install():
    """Closes Podcast Brain, puts the update in and opens it again (only on the team's copies)."""
    try:
        return updates.install()
    except updates.UpdateProblem as e:
        raise HTTPException(409, str(e))


# ---- one shared Podcast Brain for the team's computers (app/shared.py)
@app.get("/api/shared")
def shared_status():
    return shared.status()


@app.post("/api/shared/connect")
def shared_connect(body: dict = Body(...)):
    return _covers(shared.connect, str(body.get("folder") or ""), str(body.get("name") or ""))


@app.post("/api/shared/disconnect")
def shared_disconnect():
    return shared.disconnect()


@app.post("/api/shared/back")
def shared_back(body: dict = Body(...)):
    return _covers(shared.bring_back, str(body.get("kind") or ""), str(body.get("id") or ""))


@app.get("/api/episodes")
def episodes():
    return [derive.episode_summary(ep) for ep in store.episode_ids()]


@app.post("/api/episodes/{ep}/delete")
def episode_delete_one(ep: str):
    try:
        return episode_delete.delete(ep)
    except actions.ActionError as e:
        raise HTTPException(400, str(e))


@app.get("/api/deleted-episodes")
def deleted_episodes():
    return episode_delete.listing()


@app.post("/api/deleted-episodes/{ep}/restore")
def deleted_episode_restore(ep: str):
    try:
        return episode_delete.restore(ep)
    except actions.ActionError as e:
        raise HTTPException(400, str(e))


@app.post("/api/deleted-episodes/{ep}/erase")
def deleted_episode_erase(ep: str, body: dict = Body(...)):
    try:
        return episode_delete.erase(ep, body.get("confirm") or "")
    except actions.ActionError as e:
        raise HTTPException(400, str(e))


@app.get("/api/episodes/{ep}")
def episode(ep: str):
    return derive.episode_summary(_ep(ep))


@app.get("/api/episodes/{ep}/eid")
def eid(ep: str):
    return store.load_eid(_ep(ep))


@app.get("/api/episodes/{ep}/timings")
def timings(ep: str):
    """Where each piece, cut, slide and opportunity sits in the episode (start and end times)."""
    return timing.timings(store.load_eid(_ep(ep)))


@app.get("/api/episodes/{ep}/timings.csv")
def timings_csv(ep: str):
    return PlainTextResponse(timing.as_csv(store.load_eid(_ep(ep))), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{ep}_timestamps.csv"'})


@app.get("/api/episodes/{ep}/pipeline")
def pipeline(ep: str):
    return derive.pipeline(_ep(ep))


@app.get("/api/episodes/{ep}/validation")
def validation(ep: str):
    return derive.validation(_ep(ep))


@app.post("/api/episodes/{ep}/validation/run")
def validation_run(ep: str):
    """Re-runs the validator on the current EID. Writes only to a temporary folder."""
    return derive.validation(_ep(ep), fresh=True)


@app.get("/api/episodes/{ep}/inbox")
def inbox(ep: str):
    return derive.inbox(_ep(ep))


@app.post("/api/episodes/{ep}/change-requests")
def change_request_add(ep: str, body: dict = Body(...)):
    try:
        return change_request.record(_ep(ep), body.get("object_id") or "", body.get("text") or "")
    except actions.ActionError as e:
        raise HTTPException(400, str(e))


@app.get("/api/episodes/{ep}/review/{object_id}")
def review_view(ep: str, object_id: str):
    try:
        return review.view(_ep(ep), object_id)
    except KeyError:
        raise HTTPException(404, f"No piece called {object_id} in {ep}.")


@app.get("/api/episodes/{ep}/carousel-images/{carousel_id}")
def carousel_images_status(ep: str, carousel_id: str):
    try:
        return carousel_images.status(_ep(ep), carousel_id)
    except KeyError:
        raise HTTPException(404, f"No carousel called {carousel_id} in {ep}.")


@app.post("/api/episodes/{ep}/carousel-images/{carousel_id}")
def carousel_images_do(ep: str, carousel_id: str, body: dict = Body(...)):
    """do = make (grab stills, draw every slide), pick (swap one slide's still) or style (the look to show)."""
    try:
        what = body.get("do")
        if what == "make":
            return carousel_images.make(_ep(ep), carousel_id, body.get("style"))
        if what == "pick":
            return carousel_images.pick(_ep(ep), carousel_id, body.get("slide_id") or "", int(body.get("still", -1)))
        if what == "style":
            return carousel_images.set_style(_ep(ep), carousel_id, body.get("style") or "")
        raise HTTPException(400, "Say what to do: make, pick or style.")
    except KeyError:
        raise HTTPException(404, f"No carousel called {carousel_id} in {ep}.")
    except (carousel_images.CarouselProblem, ValueError) as e:
        raise HTTPException(400, str(e))


@app.get("/api/episodes/{ep}/carousel-images/{carousel_id}/zip")
def carousel_images_zip(ep: str, carousel_id: str, style: str = "Bold"):
    try:
        data, name = carousel_images.zip_bytes(_ep(ep), carousel_id, style)
    except KeyError:
        raise HTTPException(404, f"No carousel called {carousel_id} in {ep}.")
    except carousel_images.CarouselProblem as e:
        raise HTTPException(400, str(e))
    return Response(data, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.get("/api/episodes/{ep}/activity")
def episode_activity(ep: str):
    """What Podcast Brain is doing on this episode, in plain sentences, with a progress bar for the current job."""
    return activity.activity(_ep(ep))


@app.get("/api/episodes/{ep}/todo")
def todo_list(ep: str):
    return todo.todo(_ep(ep))


@app.get("/api/episodes/{ep}/objects/{object_id}/history")
def object_history(ep: str, object_id: str):
    return store.object_history(_ep(ep), object_id)


@app.get("/api/episodes/{ep}/logs/decisions", response_class=PlainTextResponse)
def decisions(ep: str):
    return store.decision_log(_ep(ep))


@app.get("/api/episodes/{ep}/logs/defects")
def defects(ep: str):
    return store.defect_log(_ep(ep))


@app.get("/api/episodes/{ep}/tasks")
def tasks(ep: str):
    return store.tasks(_ep(ep))


@app.post("/api/episodes/{ep}/actions/{action}/preview")
def action_preview(ep: str, action: str, params: dict = Body(...)):
    """Builds and validates the change in a temp folder. Writes nothing."""
    try:
        return actions.preview(_ep(ep), action, params)
    except actions.ActionError as e:
        raise HTTPException(400, str(e))


@app.post("/api/episodes/{ep}/actions/confirm")
def action_confirm(ep: str, body: dict = Body(...)):
    """The second, explicit click: runs the full write sequence for a preview."""
    try:
        return actions.confirm(_ep(ep), body.get("preview_id", ""))
    except actions.ActionError as e:
        raise HTTPException(400, str(e))


@app.post("/api/new-episode/preview")
def new_episode_preview(body: dict = Body(...)):
    try:
        return new_episode.preview(body.get("title", ""), body.get("podcast", ""))
    except actions.ActionError as e:
        raise HTTPException(400, str(e))


@app.post("/api/new-episode/confirm")
def new_episode_confirm(body: dict = Body(...)):
    try:
        return new_episode.confirm(body.get("preview_id", ""))
    except actions.ActionError as e:
        raise HTTPException(400, str(e))


@app.post("/api/episodes/{ep}/imports")
def import_start(ep: str, body: dict = Body(...)):
    """Start a Google Drive import. Returns at once; poll the job for progress."""
    try:
        return drive.start(_ep(ep), body.get("url", ""), body.get("kind", ""))
    except drive.ImportProblem as e:
        raise HTTPException(400, str(e))


@app.get("/api/episodes/{ep}/imports")
def import_list(ep: str):
    files = drive.folder_files(_ep(ep))
    return {"jobs": drive.jobs_for(ep), "files": files,
            "has_transcript": any(f["folder"] == "Original Transcript" for f in files)}


@app.get("/api/imports/{job_id}")
def import_job(job_id: str):
    j = drive.job(job_id)
    if not j:
        raise HTTPException(404, "No such import.")
    return j


@app.get("/api/episodes/{ep}/engine/plan")
def engine_next(ep: str):
    """What the engine would do next, and which of your decisions hold it back. Read-only."""
    return engine_plan.plan(_ep(ep))


@app.post("/api/episodes/{ep}/engine/dry-run")
def engine_dry_run(ep: str, body: dict = Body(default={})):
    """Build and check the next task's package on a throwaway copy. No Claude usage; the workspace is unchanged."""
    return engine_dryrun.dry_run(_ep(ep), body.get("step"))


@app.get("/api/episodes/{ep}/transcript-acceptance")
def transcript_acceptance_info(ep: str):
    """The draft transcript, its speakers and the change request, before the acceptance preview."""
    return transcript_accept.info(_ep(ep))


@app.get("/api/transcription")
def transcription_status():
    """Whether this computer can transcribe, with which engine and model, and the transcription settings."""
    return transcribe.status()


@app.get("/api/episodes/{ep}/transcriptions")
def transcription_list(ep: str):
    done = transcribe.made_from(_ep(ep))
    media = [{"file_name": f["file_name"], "transcript": (done.get(f["import"]["sha256"]) or {}).get("file_name") if f["import"] else None}
             for f in drive.folder_files(ep) if f["folder"] == "Source Media"]
    return {"jobs": transcribe.jobs_for(ep), "media": media, "status": transcribe.status(), "choice": transcribe.choice(ep)}


@app.put("/api/episodes/{ep}/transcription-choice")
def transcription_choice(ep: str, body: dict = Body(...)):
    """How this episode gets its transcript: "auto" (written on this computer) or "own" (the editor adds one)."""
    try:
        return transcribe.set_choice(_ep(ep), body.get("choice", ""))
    except transcribe.TranscribeProblem as e:
        raise HTTPException(400, str(e))


@app.post("/api/episodes/{ep}/transcriptions")
def transcription_start(ep: str, body: dict = Body(...)):
    """Transcribe one of the episode's video or audio files. Returns at once; poll the list for progress."""
    try:
        return transcribe.start(_ep(ep), body.get("file_name", ""), again=bool(body.get("again")))
    except transcribe.TranscribeProblem as e:
        raise HTTPException(400, str(e))


@app.post("/api/transcriptions/{job_id}/stop")
def transcription_stop(job_id: str):
    try:
        return transcribe.cancel(job_id)
    except transcribe.TranscribeProblem as e:
        raise HTTPException(400, str(e))


@app.get("/api/engine/claude")
def engine_claude():
    """Is Claude Code installed on this computer? Runs use the editor's Claude plan through it."""
    return engine_runner.claude_status()


@app.post("/api/episodes/{ep}/engine/run")
def engine_run(ep: str, body: dict = Body(default={})):
    """Run one task with Claude: reserve, transfer, talk to the worker, store each reply. Merging is separate."""
    try:
        return engine_runner.start(_ep(ep), body.get("step"), model=body.get("model") or None)
    except engine_runner.RunProblem as e:
        raise HTTPException(400, str(e))


@app.get("/api/episodes/{ep}/engine/runs")
def engine_runs(ep: str):
    return engine_runner.runs_for(_ep(ep))


@app.get("/api/runs/{run_id}")
def engine_run_get(run_id: str):
    r = engine_runner.get(run_id)
    if not r:
        raise HTTPException(404, "No such run.")
    return r


@app.get("/api/episodes/{ep}/engine/runs/{run_id}/merge-info")
def engine_merge_info(ep: str, run_id: str):
    """Records, requests and the versioning question for a finished task, before the merge preview."""
    try:
        return engine_merge.info(_ep(ep), run_id)
    except actions.ActionError as e:
        raise HTTPException(400, str(e))


@app.post("/api/runs/{run_id}/resume")
def engine_run_resume(run_id: str):
    try:
        return engine_runner.resume(run_id)
    except engine_runner.RunProblem as e:
        raise HTTPException(400, str(e))


@app.get("/api/settings")
def settings_get():
    from . import captions, reel_style
    return {"settings": engine_settings.load(), "kinds": engine_settings.AUTO_KINDS, "components": engine_settings.COMPONENTS,
            "models": engine_settings.MODELS,
            "caption_looks": [{"key": k, "name": v.name, "says": v.says} for k, v in captions.LOOKS.items() if k != "reel"],     # that one is the Reels Cutter's own
            "captions_available": captions.available(), "reel_style_assets": reel_style.assets()}


@app.get("/api/captions/sample/{look}")
def caption_sample(look: str, shape: str = "reel"):
    """A picture of one caption look on a plain background, so the editor can see it before choosing."""
    from fastapi.responses import FileResponse
    from . import captions
    if look not in captions.LOOKS or shape not in ("reel", "wide"):
        raise HTTPException(404, "No such caption look.")
    try:
        return FileResponse(captions.sample(look, shape), media_type="image/png")
    except captions.CaptionProblem as e:
        raise HTTPException(400, str(e))


@app.put("/api/settings")
def settings_put(body: dict = Body(...)):
    try:
        return {"settings": engine_settings.save(body)}
    except (ValueError, TypeError) as e:
        raise HTTPException(400, str(e))


@app.get("/api/playbook")
def playbook_get():
    """The show's reel playbook, whether the editor has changed it, and what Claude has learned from their decisions."""
    from . import playbook
    return playbook.info()


@app.put("/api/playbook")
def playbook_put(body: dict = Body(...)):
    from . import playbook
    try:
        return playbook.save(str(body.get("text") or ""))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/playbook/reset")
def playbook_reset():
    from . import playbook
    return playbook.reset()


@app.get("/api/episodes/{ep}/pieces")
def pieces_get(ep: str):
    """How much Claude makes for this episode: ideas to find and pieces per format (0 = no limit)."""
    return {"episode_id": ep, "limits": engine_settings.pieces_for(_ep(ep)), "max": engine_settings.PIECE_MAX}


@app.put("/api/episodes/{ep}/pieces")
def pieces_put(ep: str, body: dict = Body(...)):
    try:
        engine_settings.save({"pieces": {"episodes": {_ep(ep): body.get("limits") or {}}}})
    except (ValueError, TypeError) as e:
        raise HTTPException(400, str(e))
    return pieces_get(ep)


@app.get("/api/episodes/{ep}/people")
def people_get(ep: str):
    """Who is on this episode: the host (always the same) and the guest the editor typed."""
    return {"episode_id": ep, **engine_settings.people_for(_ep(ep)), "speakers": transcript_accept.who_is_talking(_ep(ep))}


@app.put("/api/episodes/{ep}/people")
def people_put(ep: str, body: dict = Body(...)):
    try:
        engine_settings.save({"people": {"episodes": {_ep(ep): {"guest": body.get("guest") or ""}}}})
    except (ValueError, TypeError) as e:
        raise HTTPException(400, str(e))
    return people_get(ep)


@app.post("/api/episodes/{ep}/transcript-acceptance/simple")
def transcript_accept_simple(ep: str, body: dict = Body(...)):
    """Simple mode: one click accepts the transcript with the host and guest named. Same checks and write sequence as Expert."""
    try:
        return transcript_accept.accept_simple(_ep(ep), body.get("guest") or "", body.get("host_speaker_id") or "")
    except actions.ActionError as e:
        raise HTTPException(400, str(e))


@app.post("/api/episodes/{ep}/speakers/swap")
def speakers_swap(ep: str, body: dict = Body(default={})):
    """Simple mode: the two named speakers are the wrong way round. body.expect: the names the page showed."""
    try:
        return transcript_accept.swap_simple(_ep(ep), body.get("expect"))
    except actions.ActionError as e:
        raise HTTPException(400, str(e))


@app.post("/api/episodes/{ep}/engine/runs/{run_id}/discard")
def engine_run_discard(ep: str, run_id: str, body: dict = Body(default={})):
    r = engine_runner.get(run_id)
    if not r or r["episode_id"] != _ep(ep):
        raise HTTPException(404, "There is no such task run for this episode.")
    why = (body.get("reason") or "").strip()
    if not why:
        raise HTTPException(400, "Say briefly why this task is set aside.")
    try:
        return engine_runner.discard(run_id, why)
    except engine_runner.RunProblem as e:
        raise HTTPException(400, str(e))


@app.get("/api/episodes/{ep}/engine/auto")
def auto_get(ep: str):
    s = engine_auto.state(_ep(ep))
    s["tokens_used"] = engine_runner.episode_tokens(ep)
    s["token_cap"] = engine_settings.load().get("token_cap_per_episode") or 0
    return s


@app.post("/api/episodes/{ep}/engine/auto/start")
def auto_start(ep: str):
    return engine_auto.start(_ep(ep))


@app.post("/api/episodes/{ep}/engine/auto/pause")
def auto_pause(ep: str):
    return engine_auto.pause(_ep(ep))


@app.get("/api/episodes/{ep}/engine/status-write")
def status_write_params(ep: str):
    """The params of the next status change the console makes itself (preview it with the status_write action)."""
    step = engine_plan.plan(_ep(ep))["next"]
    p = engine_orch.params_for(step) if step else None
    return {"step": step, "params": p}


@app.post("/api/runs/{run_id}/correct")
def run_correct(run_id: str, body: dict = Body(default={})):
    try:
        return engine_runner.correct(run_id, body.get("text") or None)
    except engine_runner.RunProblem as e:
        raise HTTPException(400, str(e))


@app.post("/api/runs/{run_id}/production/execute")
def run_production_execute(run_id: str):
    try:
        return engine_prod.execute(run_id)
    except engine_runner.RunProblem as e:
        raise HTTPException(400, str(e))


@app.post("/api/runs/{run_id}/production/verdict")
def run_production_verdict(run_id: str, body: dict = Body(...)):
    """Simple mode: Looks right, or what's wrong, after watching the cut on the piece's page."""
    try:
        r = engine_runner.get(run_id)
        ok = bool(body.get("looks_right"))
        if not ok and len((body.get("note") or "").strip()) < 5:
            raise engine_runner.RunProblem("Say what's wrong, so Claude can fix it.")
        return engine_prod.send_evidence(run_id, engine_prod.verdict_text(r, ok, body.get("note") or ""))
    except engine_runner.RunProblem as e:
        raise HTTPException(409, str(e))


@app.post("/api/runs/{run_id}/production/keep")
def run_production_keep(run_id: str, body: dict = Body(default={})):
    """Simple mode: Claude wouldn't finish a cut you approved; you decide to keep it as it is."""
    try:
        return engine_prod.keep_as_is(run_id, body.get("note") or "")
    except engine_runner.RunProblem as e:
        raise HTTPException(409, str(e))


@app.post("/api/runs/{run_id}/production/evidence")
def run_production_evidence(run_id: str, body: dict = Body(...)):
    try:
        return engine_prod.send_evidence(run_id, body.get("viewing_checklist", ""))
    except engine_runner.RunProblem as e:
        raise HTTPException(400, str(e))


@app.get("/api/episodes/{ep}/tasks/{task_id}")
def task_get(ep: str, task_id: str):
    try:
        return task_detail.detail(_ep(ep), task_id)
    except ValueError as e:
        raise HTTPException(404, str(e))


@app.get("/api/episodes/{ep}/quote-pick")
def quote_pick_get(ep: str):
    return {"items": quote_pick.pending(_ep(ep))}


@app.post("/api/episodes/{ep}/quote-pick")
def quote_pick_post(ep: str, body: dict = Body(...)):
    try:
        return quote_pick.record(_ep(ep), body.get("items") or [], body.get("reason", ""))
    except actions.ActionError as e:
        raise HTTPException(400, str(e))


@app.get("/api/episodes/{ep}/media")
def media_list(ep: str):
    return media.listing(_ep(ep))


@app.post("/api/episodes/{ep}/media")
async def media_upload(ep: str, request: Request, name: str = "", kind: str = ""):
    """The file is the request body (no form encoding), so large videos stream straight to disk."""
    try:
        return await media.upload(_ep(ep), name, kind, request.stream())
    except media.MediaProblem as e:
        raise HTTPException(400, str(e))


@app.get("/api/music")
def music_list():
    from . import music
    return {"on": music.on(), "tracks": music.tracks()}


@app.post("/api/music")
async def music_upload(request: Request, name: str = ""):
    from . import music
    try:
        return await music.upload(name, request.stream())
    except music.MusicProblem as e:
        raise HTTPException(400, str(e))


@app.post("/api/reel-style/{kind}")
async def reel_style_upload(kind: str, request: Request, name: str = ""):
    """The show's logo or end-card sound, for the reel end card."""
    from . import reel_style
    try:
        return await reel_style.upload(kind, name, request.stream())
    except reel_style.StyleProblem as e:
        raise HTTPException(400, str(e))


@app.get("/api/tools")
def tools_list():
    """Connected tools: the team's own accounts with stock, AI and editing tools. Keys are never sent back."""
    from . import tools
    return {"tools": tools.all_tools(), "uses": tools.USES}


def _tools_call(fn, *a):
    from . import tools
    try:
        return fn(*a)
    except tools.ToolProblem as e:
        raise HTTPException(400, str(e))
    except (TypeError, ValueError) as e:
        raise HTTPException(400, str(e))


@app.post("/api/tools")
def tools_add(body: dict = Body(...)):
    from . import tools
    return _tools_call(tools.add, body)


@app.put("/api/tools/{tid}")
def tools_update(tid: str, body: dict = Body(...)):
    from . import tools
    return _tools_call(tools.update, tid, body)


@app.delete("/api/tools/{tid}")
def tools_remove(tid: str):
    from . import tools
    _tools_call(tools.remove, tid)
    return {"ok": True}


@app.post("/api/tools/flow/backup")
def tools_flow_backup():
    from . import tools
    return _tools_call(tools.flow_second_account)


@app.post("/api/tools/{tid}/test")
def tools_test(tid: str):
    from . import tools
    return _tools_call(tools.test, tid)


@app.post("/api/tools/{tid}/setup")
def tools_setup(tid: str):
    from . import tools
    return _tools_call(tools.setup, tid)


def _broll_work(ep: str, pid: str):
    import re as _re
    from .engine import packages as _pk
    if not _re.fullmatch(r"PRD_\d{3,5}", pid):
        raise HTTPException(404, "No such production task.")
    paths = _pk.production_paths(_ep(ep), pid)
    if not (paths["work"] / "broll.json").exists():
        raise HTTPException(404, "This reel has no b-roll yet.")
    return paths


@app.get("/api/episodes/{ep}/broll/{pid}")
def broll_view(ep: str, pid: str):
    from . import reel_broll
    return reel_broll.view(_broll_work(ep, pid)["work"])


@app.get("/api/episodes/{ep}/broll/{pid}/{n}/thumb")
def broll_thumb(ep: str, pid: str, n: int):
    f = _broll_work(ep, pid)["work"] / "broll" / f"thumb_{n}.jpg"
    if not f.exists():
        raise HTTPException(404, "No picture for this moment yet.")
    return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@app.post("/api/episodes/{ep}/broll/{pid}/{n}/swap")
def broll_swap(ep: str, pid: str, n: int):
    from . import reel_broll
    paths = _broll_work(ep, pid)
    if reel_broll.status(paths["work"]).get("state") == "working":
        raise HTTPException(409, "The reel is being remade. Try again in a minute.")
    try:
        reel_broll.swap(paths["work"], n)
    except reel_broll.BrollProblem as e:
        raise HTTPException(400, str(e))
    reel_broll.remake(paths["output"], paths["work"], paths["work"] / "execution_log.txt")
    return reel_broll.view(paths["work"])


@app.post("/api/episodes/{ep}/broll/{pid}/{n}")
async def broll_supply(ep: str, pid: str, n: int, request: Request, name: str = ""):
    """The show's own clip for one b-roll moment (real footage it asked for, or a better shot)."""
    from . import reel_broll
    paths = _broll_work(ep, pid)
    try:
        await reel_broll.supply(paths["work"], n, name, request.stream())
    except reel_broll.BrollProblem as e:
        raise HTTPException(400, str(e))
    reel_broll.remake(paths["output"], paths["work"], paths["work"] / "execution_log.txt")
    return reel_broll.view(paths["work"])


@app.get("/api/episodes/{ep}/media-file")
def media_file(ep: str, path: str):
    try:
        return FileResponse(media.safe_path(_ep(ep), path))
    except media.MediaProblem as e:
        raise HTTPException(404, str(e))


# ---- compilations across episodes (app/crossep.py)
def _cross(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except crossep.CrossProblem as e:
        raise HTTPException(400, str(e))


@app.get("/api/compilations")
def compilations_status():
    return crossep.status()


@app.post("/api/compilations/find")
def compilations_find():
    return _cross(crossep.find_ideas)


@app.post("/api/compilations/pick")
def compilations_pick(body: dict = Body(...)):
    return _cross(crossep.pick, str(body.get("scan_id") or ""), int(body.get("n") or 0))


@app.post("/api/compilations/{cid}/changes")
def compilations_changes(cid: str, body: dict = Body(...)):
    return _cross(crossep.ask_for_changes, cid, str(body.get("text") or ""))


@app.post("/api/compilations/{cid}/cut")
def compilations_cut(cid: str):
    return _cross(crossep.cut, cid)


@app.get("/api/compilations/file")
def compilations_file(path: str):
    try:
        return FileResponse(crossep.file_path(path))
    except crossep.CrossProblem as e:
        raise HTTPException(404, str(e))


# ---- Instagram reel covers for the clips page (app/clip_covers.py)
def _covers(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except clip_covers.CoverProblem as e:
        raise HTTPException(400, str(e))


# ---- The Carousel Engine (app/carousels.py). Its problems are clip_covers.CoverProblem too, so _covers says them on the page.
@app.get("/api/carousels")
def carousels_status():
    return carousels.status()


@app.get("/api/carousels/setup")
def carousels_setup_status(fresh: bool = False):
    from . import carousels_setup
    return carousels_setup.status(fresh)


@app.post("/api/carousels/setup")
def carousels_setup_allow(body: dict = Body(...)):
    from . import carousels_setup
    return _covers(carousels_setup.allow, body.get("allow") is True)


@app.post("/api/carousels/videos")
def carousels_add(body: dict = Body(...)):
    return _covers(carousels.add, str(body.get("link") or ""), kind=str(body.get("kind") or "youtube"), size=str(body.get("size") or "clip"), guest=str(body.get("guest") or ""),
                   direction=str(body.get("direction") or ""))


@app.post("/api/carousels/stop")
def carousels_stop():
    return _covers(carousels.stop)


@app.post("/api/carousels/videos/{sid}/again")
def carousels_again(sid: str, body: dict = Body({})):
    return _covers(carousels.again, sid, pictures_too=body.get("pictures") is True)


@app.post("/api/carousels/videos/{sid}/host")
def carousels_host(sid: str, body: dict = Body(...)):
    face = body.get("face")
    return _covers(carousels.this_is_host, sid, face if isinstance(face, int) else None)


@app.post("/api/carousels/videos/{sid}/guest")
def carousels_guest(sid: str, body: dict = Body(...)):
    return _covers(carousels.set_guest, sid, str(body.get("name") or ""))


@app.post("/api/carousels/videos/{sid}/topics")
def carousels_topics(sid: str, body: dict = Body(...)):
    return _covers(carousels.more_topics, sid, str(body.get("direction") or ""))


@app.post("/api/carousels/videos/{sid}/topics/{tid}/drop")
def carousels_drop(sid: str, tid: str, body: dict = Body(...)):
    return _covers(carousels.drop_topic, sid, tid, body.get("back") is True)


@app.post("/api/carousels/videos/{sid}/topics/{tid}/make")
def carousels_make(sid: str, tid: str, body: dict = Body(...)):
    angle = body.get("angle")
    return _covers(carousels.make, sid, tid, angle=angle if isinstance(angle, int) else None, direction=str(body.get("direction") or ""), explained=body.get("explainer") is True)


@app.post("/api/carousels/videos/{sid}/explainers")
def carousels_find_explainers(sid: str, body: dict = Body({})):
    return _covers(carousels.find_explainers, sid, afresh=body.get("afresh") is True)


@app.post("/api/carousels/remove/{xid}")
def carousels_remove(xid: str):
    return _covers(carousels.remove, xid)


@app.get("/api/carousels/file")
def carousels_file(path: str, small: bool = False):
    try:
        return FileResponse(carousels.small_copy(path) if small else carousels.file_path(path))
    except clip_covers.CoverProblem as e:
        raise HTTPException(404, str(e))


@app.get("/api/carousels/learned")
def carousels_learned():
    from . import clip_covers_learning
    return clip_covers_learning.page(carousels.book())


@app.post("/api/carousels/learned")
def carousels_learned_add(body: dict = Body(...)):
    from . import clip_covers_learning
    return _covers(clip_covers_learning.add, str(body.get("text") or ""), str(body.get("about") or "texts"), carousels.book())


@app.post("/api/carousels/learned/now")
def carousels_learned_now():
    from . import clip_covers_learning
    return _covers(clip_covers_learning.learn_now, carousels.book())


@app.post("/api/carousels/learned/{pid}")
def carousels_learned_edit(pid: str, body: dict = Body(...)):
    from . import clip_covers_learning
    return _covers(clip_covers_learning.edit, pid, text=None if body.get("text") is None else str(body["text"]), on=body.get("on") if isinstance(body.get("on"), bool) else None,
                   remove=body.get("remove") is True, b=carousels.book())


# ---- The Reels Cutter (app/reels_cutter.py)
@app.get("/api/reels-cutter")
def reels_status():
    return reels_cutter.status()


@app.get("/api/reels-cutter/episodes")
def reels_episodes():
    return reels_cutter.episodes()


@app.post("/api/reels-cutter/videos")
def reels_add(body: dict = Body(...)):
    return _covers(reels_cutter.add, str(body.get("link") or ""), episode=str(body.get("episode") or ""), size=str(body.get("size") or "clip"), guest=str(body.get("guest") or ""),
                   direction=str(body.get("direction") or ""))


@app.post("/api/reels-cutter/stop/{lane}")
def reels_stop(lane: str):
    return _covers(reels_cutter.stop, lane)


@app.post("/api/reels-cutter/cut")
def reels_cut(body: dict = Body(...)):
    ids = body.get("moments")
    return _covers(reels_cutter.cut, [str(x) for x in ids] if isinstance(ids, list) else [], body["captions"] if isinstance(body.get("captions"), bool) else None)


@app.post("/api/reels-cutter/videos/{sid}/{what}")
def reels_video(sid: str, what: str, body: dict = Body({})):
    do = {"again": lambda: reels_cutter.again(sid), "more": lambda: reels_cutter.more(sid, str(body.get("direction") or "")), "guest": lambda: reels_cutter.set_guest(sid, str(body.get("name") or "")),
          "free": lambda: reels_cutter.free_space(sid), "remove": lambda: reels_cutter.remove(sid)}.get(what)
    if not do:
        raise HTTPException(404, "There is no such button.")
    return _covers(do)


@app.post("/api/reels-cutter/moments/{mid}/{what}")
def reels_moment(mid: str, what: str, body: dict = Body({})):
    by = body.get("by")
    do = {"change": lambda: reels_cutter.change(mid, str(body.get("direction") or "")), "undo": lambda: reels_cutter.undo(mid), "drop": lambda: reels_cutter.drop(mid, body.get("back") is True),
          "nudge": lambda: reels_cutter.nudge(mid, str(body.get("edge") or ""), float(by) if isinstance(by, (int, float)) else 0), "reactions": lambda: reels_cutter.reactions(mid, body.get("on") is True),
          "captions": lambda: reels_cutter.type_captions(mid, body["lines"], body["screen"] if isinstance(body.get("screen"), list) else None) if isinstance(body.get("lines"), list) else reels_cutter.switch_captions(mid, body.get("on") is not False)}.get(what)
    if not do:
        raise HTTPException(404, "There is no such button.")
    return _covers(do)


@app.get("/api/reels-cutter/moments/{mid}/video")
def reels_file(mid: str, download: bool = False, captions: bool = False):
    try:
        if download:
            f, name = reels_cutter.downloaded(mid, captions)
            return FileResponse(f, filename=name)
        return FileResponse(reels_cutter.watch(mid, captions))
    except clip_covers.CoverProblem as e:
        raise HTTPException(404, str(e))


@app.get("/api/reels-cutter/moments/{mid}/captions")
def reels_caption_file(mid: str, screen: bool = False):
    from urllib.parse import quote
    try:
        text, name = reels_cutter.caption_file(mid, screen)
    except clip_covers.CoverProblem as e:
        raise HTTPException(404, str(e))
    return Response(text.encode("utf-8"), media_type="application/x-subrip", headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


@app.get("/api/reels-cutter/learned")
def reels_learned():
    from . import clip_covers_learning
    return clip_covers_learning.page(reels_cutter.book())


@app.post("/api/reels-cutter/learned")
def reels_learned_add(body: dict = Body(...)):
    from . import clip_covers_learning
    return _covers(clip_covers_learning.add, str(body.get("text") or ""), str(body.get("about") or "texts"), reels_cutter.book())


@app.post("/api/reels-cutter/learned/now")
def reels_learned_now():
    from . import clip_covers_learning
    return _covers(clip_covers_learning.learn_now, reels_cutter.book())


@app.post("/api/reels-cutter/learned/{pid}")
def reels_learned_edit(pid: str, body: dict = Body(...)):
    from . import clip_covers_learning
    return _covers(clip_covers_learning.edit, pid, text=str(body["text"]) if "text" in body else None, on=body["on"] if isinstance(body.get("on"), bool) else None,
                   remove=body.get("remove") is True, b=reels_cutter.book())


# ---- one carousel from several podcasts (app/carousels_compile.py)
@app.get("/api/carousels/compilations")
def compile_status():
    return carousels_compile.status()


@app.post("/api/carousels/compilations")
def compile_add(body: dict = Body(...)):
    return _covers(carousels_compile.add, body.get("links") if isinstance(body.get("links"), list) else [], brief=str(body.get("brief") or ""), look=str(body.get("look") or "guest"))


@app.post("/api/carousels/compilations/{kid}/again")
def compile_again(kid: str, body: dict = Body({})):
    return _covers(carousels_compile.again, kid, str(body["brief"]) if "brief" in body else None)


@app.post("/api/carousels/compilations/{kid}/host")
def compile_host(kid: str, body: dict = Body(...)):
    face = body.get("face")
    return _covers(carousels_compile.this_is_host, kid, face if isinstance(face, int) else None)


@app.post("/api/carousels/compilations/{kid}/podcasts/{sid}/guest")
def compile_guest(kid: str, sid: str, body: dict = Body(...)):
    return _covers(carousels_compile.set_guest, kid, sid, str(body.get("name") or ""))


@app.post("/api/carousels/compilations/{kid}/podcasts/{sid}/remove")
def compile_leave_out(kid: str, sid: str):
    return _covers(carousels_compile.leave_out, kid, sid)


@app.post("/api/carousels/compilations/{kid}/podcasts/{sid}/picture")
async def compile_upload(kid: str, sid: str, request: Request):
    data = await _picture(request)
    return await run_in_threadpool(_covers, carousels_compile.upload, kid, sid, data)


@app.post("/api/carousels/compilations/{kid}/moments/{mid}/who")
def compile_said_by(kid: str, mid: str, body: dict = Body(...)):
    return _covers(carousels_compile.said_by, kid, mid, str(body.get("who") or ""))


@app.post("/api/carousels/compilations/{kid}/make")
def compile_make(kid: str, body: dict = Body(...)):
    return _covers(carousels_compile.make, kid, body.get("moments") if isinstance(body.get("moments"), list) else [])


@app.post("/api/carousels/{cid}/slides/{n}/podcast-picture")
def compile_picture(cid: str, n: int, body: dict = Body(...)):
    return _covers(carousels_compile.use_picture, cid, n, str(body.get("picture") or ""), str(body.get("instead") or ""))


@app.post("/api/carousels/{cid}/again")
def carousels_make_again(cid: str):
    return _covers(carousels.make_again, cid)


@app.post("/api/carousels/{cid}/explain")
def carousels_explain(cid: str):
    return _covers(carousels.explain, cid)


@app.post("/api/carousels/{cid}/slides/{n}/text")
def carousels_text(cid: str, n: int, body: dict = Body(...)):
    lines = body.get("lines") if isinstance(body.get("lines"), list) else []
    return _covers(carousels.type_words, cid, n, lines=lines, quote=None if body.get("quote") is None else str(body["quote"]), english=str(body.get("english") or ""), name=str(body.get("name") or ""),
                   story=None if body.get("story") is None else str(body["story"]), **{k: body[k] for k in ("body", "block") if isinstance(body.get(k), list)})


@app.post("/api/carousels/{cid}/slides/{n}/picture")
def carousels_picture(cid: str, n: int, body: dict = Body(...)):
    return _covers(carousels.use_still, cid, n, str(body.get("who") or ""), str(body.get("still") or ""))


@app.post("/api/carousels/{cid}/steer")
def carousels_steer(cid: str, body: dict = Body(...)):
    n = body.get("slide")
    return _covers(carousels.steer, cid, str(body.get("direction") or ""), n=n if isinstance(n, int) else 0)


@app.post("/api/carousels/{cid}/design")
def carousels_design(cid: str, body: dict = Body(...)):
    if isinstance(body.get("use"), int):
        return _covers(carousels.use_design, cid, body["use"])
    return _covers(carousels.design, cid, str(body.get("direction") or ""))


@app.post("/api/carousels/{cid}/draft")
def carousels_draft(cid: str, body: dict = Body(...)):
    return _covers(carousels.use_draft, cid, body.get("use") is True)


@app.post("/api/carousels/{cid}/version")
def carousels_version(cid: str, body: dict = Body(...)):
    n = body.get("n")
    return _covers(carousels.go_to, cid, n if isinstance(n, int) else 0)


@app.get("/api/carousels/{cid}/zip")
def carousels_zip(cid: str):
    data, name = _covers(carousels.as_zip, cid)
    from urllib.parse import quote
    return Response(data, media_type="application/zip", headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


@app.get("/api/clip-covers")
def covers_status():
    return clip_covers.status()


@app.post("/api/clip-covers/check")
def covers_check():
    return _covers(clip_covers.check_inbox)


@app.post("/api/clip-covers/drive")
def covers_drive(body: dict = Body(...)):
    from . import clip_drive
    return _covers(clip_drive.start, str(body.get("link") or ""))


@app.post("/api/clip-covers/drive/cancel")
def covers_drive_cancel():
    from . import clip_drive
    return _covers(clip_drive.cancel)


@app.post("/api/clip-covers/stop")
def covers_stop():
    """Stop the job that is running. What a clip had before stays."""
    return _covers(clip_covers.stop)


@app.post("/api/clip-covers/photo-drive")
def covers_photo_drive(body: dict = Body(...)):
    """The team's own photos of the host and one guest, from a Drive link."""
    from . import clip_drive_photos
    return _covers(clip_drive_photos.start, str(body.get("link") or ""), str(body.get("guest") or ""))


@app.post("/api/clip-covers/photo-drive/cancel")
def covers_photo_drive_cancel():
    from . import clip_drive_photos
    return _covers(clip_drive_photos.cancel)


@app.post("/api/clip-covers/people-photo")
def covers_people_photo(body: dict = Body(...)):
    """Who is on a photo the team gave (person), or take it off (remove)."""
    from . import clip_drive_photos
    key = str(body.get("key") or "")
    return _covers(clip_drive_photos.remove, key) if body.get("remove") is True else _covers(clip_drive_photos.belongs_to, key, str(body.get("person") or ""))


@app.get("/api/clip-covers/learned")
def covers_learned():
    from . import clip_covers_learning
    return clip_covers_learning.page()


@app.post("/api/clip-covers/learned")
def covers_learned_add(body: dict = Body(...)):
    from . import clip_covers_learning
    return _covers(clip_covers_learning.add, str(body.get("text") or ""), str(body.get("about") or "texts"))


@app.post("/api/clip-covers/learned/now")
def covers_learned_now():
    from . import clip_covers_learning
    return _covers(clip_covers_learning.learn_now)


@app.post("/api/clip-covers/learned/{pid}")
def covers_learned_edit(pid: str, body: dict = Body(...)):
    from . import clip_covers_learning
    return _covers(clip_covers_learning.edit, pid, text=None if body.get("text") is None else str(body["text"]),
                   on=body["on"] is True if "on" in body else None, remove=body.get("remove") is True)


@app.post("/api/clip-covers/make-all")
def covers_make_all():
    return _covers(clip_covers.make_all_new)


@app.post("/api/clip-covers/texts-all")
def covers_texts_all():
    """Write the menu of texts for every new clip."""
    return _covers(clip_covers_texts.write_all)


@app.post("/api/clip-covers/settings")
def covers_settings(body: dict = Body(...)):
    return _covers(clip_covers.set_settings, inbox_path=body.get("inbox"), style=body.get("style"), brand=body.get("brand"),
                   typeface=body.get("typeface"), makes=body.get("makes"), template=body.get("template"))


@app.post("/api/clip-covers/cutouts")
def covers_cutouts():
    return _covers(clip_covers.install_cutouts)


@app.get("/api/clip-covers/samples")
def covers_samples():
    return _covers(clip_covers.style_samples)


@app.get("/api/clip-covers/font-samples")
def covers_font_samples():
    return _covers(clip_covers.font_samples)


@app.get("/api/clip-covers/templates")
def covers_templates():
    """The menu of YouTube thumbnail templates, each shown with stand-ins."""
    from . import clip_covers_templates
    return _covers(clip_covers_templates.samples)


@app.get("/api/clip-covers/file")
def covers_file(path: str, small: bool = False):
    try:
        return FileResponse(clip_covers.small_copy(path) if small else clip_covers.file_path(path))
    except clip_covers.CoverProblem as e:
        raise HTTPException(404, str(e))


@app.get("/api/clip-covers/earlier")
def covers_earlier():
    """The covers worked on before, which can be loaded back onto the page."""
    return {"kept": clip_covers_earlier.listed()}


@app.post("/api/clip-covers/earlier/{kid}/load")
def covers_earlier_load(kid: str):
    return _covers(clip_covers_earlier.load_back, kid)


@app.post("/api/clip-covers/earlier/{kid}/name")
def covers_earlier_name(kid: str, body: dict = Body(...)):
    return {"kept": _covers(clip_covers_earlier.rename, kid, str(body.get("name") or ""))}


@app.post("/api/clip-covers/earlier/{kid}/remove")
def covers_earlier_remove(kid: str):
    return {"kept": _covers(clip_covers_earlier.forget, kid)}


@app.post("/api/clip-covers/{cid}/texts")
def covers_texts(cid: str, body: dict = Body(default={})):
    """Write texts for a clip to choose from, or more of them (feedback: what the editor thought of the ones before)."""
    return _covers(clip_covers_texts.write, cid, str(body.get("feedback") or ""))


@app.post("/api/clip-covers/{cid}/texts/add")
def covers_texts_add(cid: str, body: dict = Body(...)):
    """A text the editor typed goes on the menu, with one of the clip's stories."""
    return _covers(clip_covers_texts.add, cid, str(body.get("text") or ""), str(body.get("direction") or ""))


@app.post("/api/clip-covers/{cid}/mockups")
def covers_mockups(cid: str, body: dict = Body(...)):
    return _covers(clip_covers_texts.mock_up, cid, [str(x) for x in body.get("ids") or []])


@app.post("/api/clip-covers/{cid}/final")
def covers_final(cid: str, body: dict = Body(...)):
    """The finished thumbnails for the mockups the editor chose."""
    return _covers(clip_covers_texts.finish, cid, [str(x) for x in body.get("ids") or []])


@app.post("/api/clip-covers/{cid}/make")
def covers_make(cid: str):
    return _covers(clip_covers.make, cid)


@app.post("/api/clip-covers/{cid}/remove")
def covers_remove(cid: str):
    return _covers(clip_covers.remove, cid)


@app.post("/api/clip-covers/{cid}/guest")
def covers_guest(cid: str, body: dict = Body(...)):
    return _covers(clip_covers.set_guest, cid, str(body.get("guest") or ""))


@app.post("/api/clip-covers/{cid}/host-face")
def covers_host_face(cid: str, body: dict = Body(...)):
    """The editor clicked on the host among the faces found in the clip."""
    from . import clip_covers_stills
    face = body.get("face")          # null: the host isn't in this clip
    return _covers(clip_covers_stills.this_is_host, cid, face if isinstance(face, int) or face is None else -1)


@app.post("/api/clip-covers/{cid}/makes")
def covers_makes(cid: str, body: dict = Body(...)):
    return _covers(clip_covers.set_makes, cid, str(body.get("makes") or ""))


@app.post("/api/clip-covers/{cid}/template")
def covers_template(cid: str, body: dict = Body(...)):
    """The template for this clip's next covers."""
    from . import clip_covers_templates
    return _covers(clip_covers_templates.choose, cid, str(body.get("template") or ""))


@app.post("/api/clip-covers/{cid}/{n}/template")
def covers_change_template(cid: str, n: int, body: dict = Body(...)):
    """Another design for one finished thumbnail."""
    from . import clip_covers_templates
    return _covers(clip_covers_templates.change, cid, n, str(body.get("template") or ""))


@app.post("/api/clip-covers/{cid}/pillar")
def covers_pillar(cid: str, body: dict = Body(...)):
    return _covers(clip_covers.set_pillar, cid, str(body.get("pillar") or ""))


@app.post("/api/clip-covers/{cid}/changes")
def covers_changes(cid: str, body: dict = Body(...)):
    n = body.get("n")
    return _covers(clip_covers.ask_for_changes, cid, str(body.get("text") or ""), n if isinstance(n, int) else None)


@app.post("/api/clip-covers/{cid}/new-scene")
def covers_new_scene(cid: str):
    return _covers(clip_covers.new_scene, cid)


@app.post("/api/clip-covers/{cid}/{n}/photo")
def covers_photo(cid: str, n: int, body: dict = Body(...)):
    return _covers(clip_covers.swap_photo, cid, n, "host" if body.get("who") == "host" else "guest", str(body.get("key") or "") or None)


async def _picture(request: Request) -> bytes:
    """A picture sent as the request's body, read up to the size limit."""
    from . import clip_covers_story
    data = bytearray()
    async for part in request.stream():
        data += part
        if len(data) > clip_covers_story.MAX_UPLOAD:
            raise HTTPException(400, "That picture is over 40 MB. Save a smaller copy and try again.")
    return bytes(data)


@app.post("/api/clip-covers/{cid}/{n}/photo-file")
async def covers_photo_file(cid: str, n: int, request: Request, who: str = "guest", name: str = ""):
    """The editor's own photo of the guest or Himeesh for this cover."""
    from . import clip_covers_edits
    return await run_in_threadpool(_covers, clip_covers_edits.put_photo, cid, n, who, await _picture(request), name)


@app.post("/api/clip-covers/{cid}/{n}/support")
def covers_support(cid: str, n: int, body: dict = Body(...)):
    """The next picture found for the left or right place at the bottom of the YouTube thumbnail."""
    from . import clip_covers_story
    return _covers(clip_covers_story.swap, cid, n, str(body.get("side") or ""))


@app.post("/api/clip-covers/{cid}/{n}/support-file")
async def covers_support_file(cid: str, n: int, request: Request, side: str = "", name: str = ""):
    """The editor's own picture for that place."""
    from . import clip_covers_story
    return await run_in_threadpool(_covers, clip_covers_story.put, cid, n, side, await _picture(request), name)


@app.post("/api/clip-covers/{cid}/{n}/look")
def covers_look(cid: str, n: int, body: dict = Body(...)):
    """The YouTube headline's colours, and the arrow between the two pictures."""
    from . import clip_covers_edits
    return _covers(clip_covers_edits.set_look, cid, n, colours=body.get("colours"),
                   arrow=body["arrow"] is True if "arrow" in body else None, box=body.get("box"))


@app.post("/api/clip-covers/{cid}/{n}/backdrop")
def covers_backdrop(cid: str, n: int, body: dict = Body(...)):
    return _covers(clip_covers.swap_backdrop, cid, n, str(body.get("which") or ""))


@app.post("/api/clip-covers/{cid}/{n}/words")
def covers_words(cid: str, n: int, body: dict = Body(...)):
    return _covers(clip_covers.set_words, cid, n, str(body.get("hook") or ""),
                   None if body.get("accent") is None else str(body.get("accent")))


@app.post("/api/clip-covers/{cid}/{n}/direction")
def covers_direction(cid: str, n: int, body: dict = Body(...)):
    """New words for this cover in the direction the editor gives, to pick from."""
    from . import clip_covers_directions
    return _covers(clip_covers_directions.ask, cid, n, str(body.get("text") or ""))


@app.post("/api/clip-covers/{cid}/{n}/direction/use")
def covers_direction_use(cid: str, n: int, body: dict = Body(...)):
    from . import clip_covers_directions
    return _covers(clip_covers_directions.use, cid, n, str(body.get("id") or ""))


@app.post("/api/clip-covers/{cid}/{n}/layout")
def covers_layout(cid: str, n: int, body: dict = Body(...)):
    return _covers(clip_covers.set_layout, cid, n, str(body.get("layout") or ""))


@app.post("/api/clip-covers/{cid}/{n}/name")
def covers_name(cid: str, n: int, body: dict = Body(...)):
    """A name for one cover, to find it again later."""
    return _covers(clip_covers_earlier.rename_cover, cid, n, str(body.get("name") or ""))


@app.post("/api/clip-covers/{cid}/{n}/pick")
def covers_pick(cid: str, n: int):
    return _covers(clip_covers.pick, cid, n)


@app.post("/api/clip-covers/{cid}/save-all")
def covers_save_all(cid: str):
    """Every cover of the clip in 4K in Final Covers, ready to download."""
    return _covers(clip_covers.save_covers, cid)


@app.get("/api/clip-covers/{cid}/download")
def covers_download(cid: str, n: int | None = None):
    """The saved covers of a clip (or one of them): a picture, or a zip when there are more."""
    from urllib.parse import quote
    name, what = _covers(clip_covers.download, cid, n)
    head = {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"}
    if isinstance(what, bytes):
        return Response(what, media_type="application/zip", headers=head)
    return FileResponse(what, media_type="image/jpeg", headers=head)


@app.get("/api/search")
def search_all(q: str = "", ep: str | None = None):
    """Find records whose text contains every word of q. Read-only."""
    eps = [_ep(ep)] if ep else store.episode_ids()
    return search.search(q[:200], eps)


@app.get("/api/workspace/history")
def history():
    return store.workspace_history()


# ---- built frontend (production mode); dev mode uses Vite's proxy instead
DIST = Path(os.environ.get("PB_DIST") or ROOT / "frontend" / "dist")
if DIST.is_dir():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "No such API route.")
        f = (DIST / path).resolve()
        if path and DIST.resolve() in f.parents and f.is_file():
            return FileResponse(f)
        return FileResponse(DIST / "index.html")

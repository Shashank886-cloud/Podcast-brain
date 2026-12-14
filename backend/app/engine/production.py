"""Production between the two passes of Doc 16: the editor reads the script, the console runs it, collects the
evidence, the editor watches the output, and the evidence goes back to the Production Engine as pass 2.

Doc 16 §4: the agent writes the commands; the operator runs them. The console is the operator here, and it runs
nothing until the editor has read the script and pressed Run. Commands that reach the network, need admin rights or
delete outside the work folder are refused, whatever the script says."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

from .. import captions, reel_style, store
from ..actions import now_ist
from . import packages, runner

BLOCK_RE = re.compile(r"```(\w+)?\s*\n(.*?)```", re.S)
FORBIDDEN = [(re.compile(r"\b(curl|wget|ssh|scp|rsync|nc|ftp|sftp|git|pip|npm|brew|apt(-get)?)\b"), "reaches the network or installs software"),
             (re.compile(r"\bsudo\b|\bsu\s"), "asks for admin rights"),
             (re.compile(r"\brm\s+(-\w*\s+)*(/|~|\$HOME|\.\.)"), "deletes outside the work folder"),
             (re.compile(r"\b(mkfs|dd|shutdown|reboot|chmod\s+-R|chown)\b"), "changes the computer, not the media"),
             (re.compile(r"(^|\s)(https?|ftp)://"), "uses a web address")]
MEDIA_EXT = (".mp4", ".mov", ".m4v", ".mkv", ".webm", ".mp3", ".wav", ".m4a", ".aac")
IMAGE_EXT = (".png", ".jpg", ".jpeg")


def scripts_from(reply: str) -> dict:
    out = {}
    for lang, body in BLOCK_RE.findall(reply or ""):
        first = body.strip().splitlines()[0].upper() if body.strip() else ""
        if "EXECUTION SCRIPT" in first and "execution" not in out:
            out["execution"] = body
        elif "VALIDATION SCRIPT" in first and "validation" not in out:
            out["validation"] = body
        elif (lang or "").lower() == "srt" and "subtitles" not in out:
            out["subtitles"] = body
    return out


def problems(script: str) -> list[str]:
    found = []
    for n, line in enumerate(script.splitlines(), 1):
        code = line.split("#", 1)[0]
        for rx, why in FORBIDDEN:
            if rx.search(code):
                found.append(f"line {n}: {line.strip()[:120]} ({why})")
    return found


def commands(script: str) -> list[str]:
    """The programs a script calls, for the editor's summary."""
    names = []
    for line in script.splitlines():
        code = line.split("#", 1)[0].strip()
        if not code or "=" in code.split(" ")[0]:
            continue
        w = code.split()[0]
        if w not in names and re.match(r"^[\w./-]+$", w):
            names.append(w)
    return names


def stage(run_id: str) -> dict | None:
    """After pass 1: save the scripts in the work folder. Returns None when pass 1 held no execution script (a BLOCKED handoff)."""
    r = runner.get(run_id)
    last = sorted((runner.runs_dir() / run_id).glob("reply_*.md"))
    if not last:
        return None
    sc = scripts_from(last[-1].read_text(encoding="utf-8"))
    if "execution" not in sc:
        return None
    pid = r["step"]["targets"]["production_task_id"]
    paths = packages.production_paths(r["episode_id"], pid)
    paths["work"].mkdir(parents=True, exist_ok=True)
    (paths["work"] / "execute.sh").write_text(sc["execution"], encoding="utf-8")
    if "validation" in sc:
        (paths["work"] / "validate.sh").write_text(sc["validation"], encoding="utf-8")
    if "subtitles" in sc:
        (paths["work"] / f"{pid}.srt").write_text(sc["subtitles"], encoding="utf-8")
    info = {"production_task_id": pid, "work": str(paths["work"]), "output": str(paths["output"]),
            "scripts": {k: v for k, v in sc.items()},
            "problems": problems(sc["execution"]) + [f"validation {p}" for p in problems(sc.get("validation", ""))],
            "commands": commands(sc["execution"]), "ffmpeg": bool(shutil.which("ffmpeg")), "staged_at": now_ist(),
            # the show's caption look goes on after the script, unless this script draws its own (Shashank, 2026-12-11)
            "console_captions": captions.available() and not captions.burns_its_own(sc["execution"]),
            # the show's editing style (crop, push-ins, opener, end card, music) goes on after a reel's 16:9 cut (2026-12-14)
            "console_style": reel_style.PLAN in sc["execution"]}
    runner._update(run_id, production=info, status="awaiting_execution",
                   message="Pass 1 is back with a script. Read it, then press Run the script. Nothing runs until you do.")
    return info


def _run_script(path: Path, cwd: Path, log: Path, timeout: int = 3 * 3600) -> int:
    with log.open("a", encoding="utf-8") as fh:
        fh.write(f"\n=== {path.name} started {now_ist()} ===\n")
        fh.flush()
        try:
            p = subprocess.run(["bash", "-x", str(path)], cwd=cwd, stdout=fh, stderr=subprocess.STDOUT, timeout=timeout,
                               env={**__import__("os").environ, "TZ": "Asia/Kolkata"})
            code = p.returncode
        except subprocess.TimeoutExpired:
            code = 124
        fh.write(f"=== {path.name} finished {now_ist()} with exit code {code} ===\n")
    return code


def _probe(f: Path) -> dict | None:
    exe = shutil.which("ffprobe")
    if not exe:
        return None
    p = subprocess.run([exe, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(f)], capture_output=True, text=True, timeout=120)
    try:
        return json.loads(p.stdout) if p.returncode == 0 else {"error": p.stderr[-500:]}
    except ValueError:
        return {"error": "ffprobe output unreadable"}


def _decode_check(f: Path) -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        return "not run: ffmpeg is not installed"
    p = subprocess.run([exe, "-v", "error", "-i", str(f), "-f", "null", "-"], capture_output=True, text=True, timeout=1800)
    return "clean (no decode errors)" if p.returncode == 0 and not p.stderr.strip() else f"exit {p.returncode}: {p.stderr.strip()[:800]}"


def execute(run_id: str, *, background: bool = True) -> dict:
    r = runner.get(run_id)
    if r["status"] != "awaiting_execution" or not r.get("production"):
        raise runner.RunProblem("There is no staged script waiting to run for this task.")
    if r["production"]["problems"]:
        raise runner.RunProblem("The script has commands the console won't run:\n- " + "\n- ".join(r["production"]["problems"]) +
                                "\nSend the component a correction instead.")
    runner._update(run_id, status="executing", executing_since=time.time(), message="Running the script…")

    def go():
        try:
            _execute(run_id)
        except Exception as e:  # noqa: BLE001
            runner._update(run_id, status="needs_you", message=f"Running the script failed: {e}")
    if background:
        threading.Thread(target=go, daemon=True).start()
    else:
        go()
    return runner.get(run_id)


def _execute(run_id: str):
    r = runner.get(run_id)
    info = r["production"]
    work, out = Path(info["work"]), Path(info["output"])
    out.mkdir(parents=True, exist_ok=True)
    log = work / "execution_log.txt"
    before = {p for p in out.rglob("*") if p.is_file()}
    code = _run_script(work / "execute.sh", work, log)
    styled = []
    if code == 0 and info.get("console_style"):
        runner._update(run_id, message="The cut is made. Adding the show's editing style and captions…")
        new = sorted(p for p in out.rglob("*") if p.is_file() and p not in before and "work" not in p.relative_to(out).parts)
        srt = work / f"{info['production_task_id']}.srt"
        styled = reel_style.finish(out, work, new, srt.read_text(encoding="utf-8") if srt.exists() else None, log)
    elif code == 0 and info.get("console_captions"):
        runner._update(run_id, message="The cut is made. Adding the show's captions…")
        new = sorted(p for p in out.rglob("*") if p.is_file() and p not in before and "work" not in p.relative_to(out).parts)
        srt = work / f"{info['production_task_id']}.srt"
        styled = captions.finish(out, work, new, srt.read_text(encoding="utf-8") if srt.exists() else None, log)
    vcode = _run_script(work / "validate.sh", work, log) if (work / "validate.sh").exists() else None
    made = sorted(p for p in out.rglob("*") if p.is_file() and p not in before and "work" not in p.relative_to(out).parts)
    media = [p for p in made if p.suffix.lower() in MEDIA_EXT]
    grabs = sorted(p for p in work.rglob("*") if p.suffix.lower() in IMAGE_EXT)
    ev = {"exit_code": code, "validation_exit_code": vcode, "finished_at": now_ist(),
          "captions": styled,
          "outputs": [{"file": str(p.relative_to(store.episode_dir(r["episode_id"]))), "bytes": p.stat().st_size,
                       "ffprobe": _probe(p), "decode_check": _decode_check(p)} for p in media],
          "other_files": [str(p.relative_to(out)) for p in made if p not in media],
          "frame_grabs": [str(p.relative_to(store.episode_dir(r["episode_id"]))) for p in grabs]}
    (work / "evidence.json").write_text(json.dumps(ev, indent=1, ensure_ascii=False), encoding="utf-8")
    info = {**info, "evidence": ev}
    msg = ("The script ran" + (" cleanly" if code == 0 else f" but stopped with exit code {code}") +
           f". {len(media)} output file(s). Watch the output in the player, fill in the viewing checklist, then send the evidence for pass 2.")
    runner._update(run_id, production=info, status="awaiting_viewing", message=msg)


def _style_note(st: dict) -> str:
    return (f"the show's editing style made it 1080x1920 from your 16:9 cut ({st['cut_s']} s cut -> {st['reel_s']} s reel "
            f"with the end card; {st['pauses_tightened_s']} s of pauses tightened; {st['parts']} parts over {st['shots']} "
            f"camera shots, faces found in {st['faces_found']}; opener: {'yes' if st['opener'] else 'no'}; music: "
            f"{st['music'] or 'none'}; the 16:9 cut is kept as work/style_source.mp4)")


def _captions_note(done: list[dict]) -> str:
    if not done:
        return ""
    parts = [f"{d['file']}: " + (f"burned in, look '{d['look_name']}', {d['cues']} captions from your subtitle file" if "look" in d
             else _style_note(d["style"]) if "style" in d else d.get("failed") or d.get("skipped") or "") for d in done]
    return ("- Captions added by the console after your script (the editor's caption look; your script left the picture "
            "clean, and the clean copy is in work/clean): " + "; ".join(parts) + "\n")


def evidence_text(r: dict, viewing: str) -> str:
    info = r["production"]
    ev = info["evidence"]
    work = Path(info["work"])
    log = (work / "execution_log.txt").read_text(encoding="utf-8", errors="replace") if (work / "execution_log.txt").exists() else "(no log)"
    if len(log) > 60000:
        log = log[:20000] + "\n…(middle of the log left out; the full log is execution_log.txt in the work folder)…\n" + log[-30000:]
    probes = "\n".join(f"{o['file']} ({o['bytes']} bytes); decode check: {o['decode_check']}\n```json\n{json.dumps(o['ffprobe'], indent=1)}\n```"
                       for o in ev["outputs"]) or "No output media file was produced."
    return ("PASS:\n2 EVIDENCE AND RECORDS\n\nPASS 2 EVIDENCE:\n"
            f"- ffprobe of every output and the decode-check result:\n{probes}\n"
            f"- Execution log with commands and exit codes (execution script exit code {ev['exit_code']}, validation script "
            f"exit code {ev['validation_exit_code']}):\n```\n{log}\n```\n"
            "- Trim points used and how they were found: as logged above (the console used the trim points in your script; it changed nothing).\n"
            + _captions_note(ev.get("captions") or []) +
            "- Boundary checks (PROVISIONAL cuts) and wording checks (NEEDS_MEDIA_CHECK cuts): in the operator viewing checklist below.\n"
            f"- Frame grabs: {', '.join(ev['frame_grabs']) or 'none were made'}\n"
            f"- Operator viewing checklist (the editor watched the output):\n{viewing.strip()}\n"
            f"- Output file names and locations: {', '.join(o['file'] for o in ev['outputs']) or 'none'}"
            + (f"; other files: {', '.join(ev['other_files'])}" if ev["other_files"] else "") +
            "\n\nNow do pass 2: Sections A and G–M of Document 16 Section 22, ending with the JSON block "
            "(production task with its final status, and a source asset record for each rendered output, using the reserved AST IDs).")


def verdict_text(r: dict, looks_right: bool, note: str = "") -> str:
    """The editor watched the cut on its piece's page and pressed Looks right, or said what is wrong."""
    ev = (r.get("production") or {}).get("evidence") or {}
    auto = "; ".join(f"{Path(o['file']).name}: decode check {o.get('decode_check')}" for o in ev.get("outputs") or []) or "no output file"
    if looks_right:
        head = ("The editor watched the whole output on the piece's page in the Operator Console and confirmed it looks right: "
                "it starts and ends at the intended words, nothing that should be there is cut off, picture and sound are in "
                "sync, and any subtitles match the speech.")
    else:
        head = f"The editor watched the whole output and found a problem: {note.strip()}"
    return f"{head} Automatic checks: execution exit code {ev.get('exit_code')}; {auto}."


FRAMES_MAX = 60


def share_frames(run_id: str) -> list[str]:
    """Copy the frame grabs and contact sheets into the agent's folder, so Claude can open them itself. Claude's
    session reads only its own folder; without this it asks the editor to describe every frame (Dean reel 1, TSK_0108)."""
    import shutil
    r = runner.get(run_id)
    work = Path((r.get("production") or {}).get("work") or "")
    if not work.is_dir():
        return []
    dest = runner.runs_dir() / run_id / "agent" / "frames"
    dest.mkdir(parents=True, exist_ok=True)
    pics = sorted((p for p in work.rglob("*") if p.suffix.lower() in IMAGE_EXT), key=lambda p: p.stat().st_mtime, reverse=True)
    out = []
    for p in pics[:FRAMES_MAX]:
        name = "_".join(p.relative_to(work).parts)
        shutil.copy2(p, dest / name)
        out.append(f"frames/{name}")
    return sorted(out)


def frames_note(frames: list[str]) -> str:
    if not frames:
        return ""
    return ("\n\nFRAME GRABS AND CONTACT SHEETS: these are in your folder; open them with Read and check the on-screen text, "
            "framing, chapter cards and anything else you need to see yourself, instead of asking the editor: "
            + ", ".join(frames) + ". The editor watched the whole video. If the frames and the evidence show it is right, "
            "mark the task COMPLETED and register the output. Say FAILED only for a problem you can see.")


def refused(r: dict) -> str | None:
    """Claude won't finish a cut the editor approved, for a problem it sees in the frames: its reason, in its words."""
    if r.get("component") != "Production Engine" or r.get("status") != "replied" or r.get("editor_decided") \
            or "confirmed it looks right" not in (r.get("evidence_text") or ""):
        return None
    from . import merge
    try:
        c = merge.combine(r)
    except Exception:  # noqa: BLE001
        return None
    if not any(p.get("production_status") == "FAILED" for p in c["proposal"].get("production_tasks") or []):
        return None
    last = sorted((runner.runs_dir() / r["run_id"]).glob("reply_*.md"))
    text = last[-1].read_text(encoding="utf-8", errors="replace") if last else ""
    return text.split("```")[0].strip()[:1500] or "Claude found something in the video that doesn't match the reel's instructions."


def keep_as_is(run_id: str, note: str = "") -> dict:
    """The editor's decision: keep the video exactly as it is (Shashank, 2026-12-10, reel 1: "keep it as it is")."""
    text = ("THE EDITOR'S DECISION: the editor has read what you found, watched the whole video again, and decided to keep it "
            "exactly as it is. What you flagged stays in the reel (for example the episode's own illustrations, photos and "
            "cards). " + (f"The editor's words: {note.strip()} " if note.strip() else "") +
            "This decision overrides the editing notes for this render: record it in the execution log under deviations as "
            "approved by the editor, mark the production task COMPLETED, and register the output with the reserved AST IDs. "
            "Reply with one JSON block restating the production task and the new source asset record.")
    return runner.tell(run_id, text)


def send_evidence(run_id: str, viewing: str, *, background: bool = True) -> dict:
    r = runner.get(run_id)
    if r["status"] != "awaiting_viewing":
        raise runner.RunProblem("The evidence is not ready to send.")
    if len((viewing or "").strip()) < 10:
        raise runner.RunProblem("Write the viewing checklist: what you watched and what you saw at each cut boundary.")
    text = evidence_text(r, viewing) + frames_note(share_frames(run_id))
    runner._update(run_id, evidence_text=text, status="running", message="Sending the evidence for pass 2…")
    if background:
        threading.Thread(target=runner._safe, args=(runner._talk, run_id), daemon=True).start()
    else:
        runner._safe(runner._talk, run_id)
    return runner.get(run_id)

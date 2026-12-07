"""Dry run: build and check the next task's package on a throwaway copy of the workspace.

It runs the real toolkit steps (reserve, checkpoint, transfer, close) on the copy, so the editor sees
exactly the package an agent would get, with no Claude usage and nothing written to the real workspace."""
from __future__ import annotations

import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from zoneinfo import ZoneInfo

from .. import store
from ..config import workspace_root
from . import kit, packages, plan

IST = ZoneInfo("Asia/Kolkata")
DEVA = re.compile(r"[ऀ-ॿ]")


def est_tokens(text: str) -> int:
    """Rough token count: Devanagari is dense in tokens, English and JSON about 4 characters a token."""
    d = len(DEVA.findall(text))
    return int(d * 0.8 + (len(text) - d) / 3.8)


def _run(args, ws: Path) -> dict:
    env = {**os.environ, "TZ": "Asia/Kolkata"}
    p = subprocess.run([sys.executable, *args], capture_output=True, text=True, timeout=300, env=env)
    return {"command": " ".join([Path(args[0]).name] + [a if len(a) < 80 else a[:77] + "…" for a in args[1:]]).replace(str(ws), "WS"),
            "exit_code": p.returncode, "output": (p.stdout + p.stderr).strip().replace(str(ws), "WS")[-4000:]}


def dry_run(ep: str, step: dict | None = None) -> dict:
    real = workspace_root()
    pl = plan.plan(ep)
    step = step or pl["next"]
    if not step:
        return {"ok": False, "episode_id": ep, "message": "There is no agent task to run now.", "gates": pl["gates"]}
    if not step.get("needs_agent", True):
        return {"ok": True, "episode_id": ep, "step": step, "operator_only": True,
                "message": "This step is an Orchestration status write, made by the console itself, not by an agent. It has no package."}
    eid = store.load_eid(ep)
    pkg = packages.build(ep, step, eid)
    before = {p: store.sha256(real / p) for p in ("WORKSPACE_MANIFEST.json", "Podcast Brain/id_ledger/next_free.csv",
                                                  "Podcast Brain/id_ledger/reservation_log.csv")}
    steps, checks = [], []
    with tempfile.TemporaryDirectory(prefix="pb_dryrun_") as tmp:
        ws = Path(tmp) / "Podcast_Brain_Workspace"
        shutil.copytree(real, ws, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        lib = ws / "Podcast Brain"
        tk = ws / "toolkit" / "workspace.py"
        ok_ = ws / "operator" / "operator_kit.py"
        r = _run([str(tk), "reserve", str(lib), "--task", "NEW", "--episode", ep, "--component", pkg.component,
                  *[f"{p}:{n}" for p, n in pkg.reserve.items()]], ws)
        steps.append(r)
        task = re.search(r"Task ID:\s*(TSK_\d{4})", r["output"])
        if r["exit_code"] != 0 or not task:
            return {"ok": False, "episode_id": ep, "step": step, "steps": steps, "message": "Reserving IDs failed on the copy."}
        task_id = task.group(1)
        blocks = {p: (f"{p}_{a}", f"{p}_{z}") for p, a, z in re.findall(r"([A-Z]+)_(\d{4})–[A-Z]+_(\d{4})", r["output"])}
        now = datetime.datetime.now(IST).replace(microsecond=0).isoformat()
        text, unfilled = packages.starter_text(pkg, ep, task_id, now, blocks, eid["eid_version"])
        stage = Path(tmp) / "stage"
        stage.mkdir()
        (stage / f"{task_id}_starter.txt").write_text(text, encoding="utf-8")
        att_paths = []
        for name, content in pkg.attachments.items():
            p = stage / name
            p.write_bytes(packages.as_bytes(content))
            att_paths.append(str(p))
        steps.append(_run([str(ok_), "checkpoint", str(ws), "--note", f"{ep}: dry run of {task_id} (throwaway copy)"], ws))
        steps.append(_run([str(ok_), "transfer", str(ws), "--episode", ep, "--task", task_id, "--component", pkg.component,
                           "--starter", str(stage / f"{task_id}_starter.txt"), "--attach", *att_paths,
                           "--expected", pkg.expected or "Structured handoff ending with one JSON block"], ws))
        for p in blocks:
            steps.append(_run([str(tk), "close", str(lib), "--task", task_id, "--prefix", p, "--last", "none"], ws))
        out_dir = next((ws / "Podcast Brain" / "Episode Workspaces" / ep / "Component Outputs").glob(f"*/{task_id}/OUT"), None)
        files = []
        visible_text = text
        if out_dir:
            man = json.loads((out_dir / "TRANSFER_MANIFEST.json").read_text(encoding="utf-8"))
            for f in man["files"]:
                b = (out_dir / f["name"]).read_bytes()
                files.append({"name": f["name"], "purpose": f["purpose"], "bytes": len(b), "sha256": f["sha256"],
                              "tokens": est_tokens(b.decode("utf-8", "replace"))})
            # what the agent will actually see: for blind scoring, a redacted view (DEF-002)
            agent_view = {}
            for f in man["files"]:
                raw = (out_dir / f["name"]).read_bytes()
                if pkg.redact_preliminary and f["name"].endswith(".json"):
                    obj, removed = packages.redact_scores(json.loads(raw), pkg.redact_preliminary)
                    agent_view[f["name"]] = json.dumps(obj, ensure_ascii=False)
                else:
                    agent_view[f["name"]] = raw.decode("utf-8", "replace")
            visible_text = "\n".join(agent_view.values())
        else:
            man = None
        prompt_t = est_tokens(kit.prompt_path(pkg.component).read_text(encoding="utf-8"))
        pi_t = est_tokens(kit.project_instructions().read_text(encoding="utf-8"))
        know_t = sum(est_tokens(p.read_text(encoding="utf-8")) for p in kit.project_knowledge())
        starter_t = est_tokens(text)
        pkg_t = sum(f["tokens"] for f in files if not f["name"].endswith("_starter.txt"))

    after = {p: store.sha256(real / p) for p in before}
    checks.append(("Real workspace unchanged", before == after, "Ledger and manifest hashes are identical after the dry run."))
    checks.append(("Every starter field filled", not unfilled, ", ".join(unfilled) if unfilled else "No [placeholder] left in the Kit template."))
    checks.append(("Clock time injected", now in text, f"Task time {now} (India time, read from the clock)."))
    checks.append(("Output shape given", "```json" in text, f"Fixed JSON shape '{pkg.shape}' (gap K-01)."))
    checks.append(("Toolkit steps succeeded", all(s["exit_code"] == 0 for s in steps), "reserve, checkpoint, transfer and close all exited 0."))
    if pkg.redact_preliminary:
        leak = re.search(r'"scoring_role":\s*"PRELIMINARY"[^}]*"total_score":\s*\d', visible_text) and \
            re.search(r'"scoring_model_id":\s*"COMPILATION"', visible_text)
        checks.append(("Blind scoring", not leak, "No preliminary compilation score is visible to the agent before pass 2 (DEF-002)."))
    if pkg.kind == "QC":
        checks.append(("QC independence", not any("reply" in f["name"] for f in files),
                       "The package holds records only, never another agent's conversation."))
    return {
        "ok": all(c[1] for c in checks), "episode_id": ep, "step": step, "task_id_on_copy": task_id,
        "component": pkg.component, "task_type": pkg.task_type,
        "reservations": {p: f"{a}–{b}" for p, (a, b) in blocks.items()},
        "starter": text, "files": files, "manifest": man, "turns": pkg.turns, "web_search": pkg.web_search,
        "facts": pkg.facts, "steps": steps,
        "checks": [{"check": c, "ok": o, "detail": d} for c, o, d in checks],
        "usage_estimate": {
            "always_sent": pi_t + prompt_t + starter_t,
            "project_instructions": pi_t, "component_prompt": prompt_t, "starter": starter_t,
            "package_files_if_all_read": pkg_t, "project_knowledge_if_all_read": know_t,
            "turns": 1 + len(pkg.turns),
            "note": "Rough token counts. The agent reads package files and Project Knowledge as it needs them, so real use lies between "
                    "'always sent' and the total. Each extra turn re-reads the conversation so far.",
        },
        "message": "Dry run complete on a throwaway copy. Nothing was sent to Claude and the real workspace is unchanged.",
    }

#!/usr/bin/env python3
"""A stand-in for `claude -p --output-format json`, so engine tests never use a real Claude plan.

Each call is logged to $FAKE_CLAUDE_LOG (one JSON line: args, cwd, message head, whether an API key was passed).
$FAKE_CLAUDE_SCENARIO: ok (default) | limit_on_N (call N reports a plan limit once) | no_json | error
"""
import json
import os
import re
import sys
import uuid
from pathlib import Path

args = sys.argv[1:]
if args == ["--version"]:
    print("9.9.9 (fake Claude Code)")
    sys.exit(0)
msg = sys.stdin.read()
log = Path(os.environ["FAKE_CLAUDE_LOG"])
calls = log.read_text().count("\n") + 1 if log.exists() else 1
scenario = os.environ.get("FAKE_CLAUDE_SCENARIO", "ok")
session = args[args.index("--resume") + 1] if "--resume" in args else str(uuid.uuid4())
with log.open("a") as fh:
    fh.write(json.dumps({"n": calls, "args": args, "cwd": os.getcwd(), "head": msg[:200], "has_task": re.findall(r"TSK_\d{4}", msg)[:1],
                         "api_key": "ANTHROPIC_API_KEY" in os.environ, "tz": os.environ.get("TZ"),
                         "files": sorted(str(p.relative_to(os.getcwd())) for p in Path(os.getcwd()).rglob("*") if p.is_file())}) + "\n")
usage = {"input_tokens": 1000, "cache_creation_input_tokens": 200, "cache_read_input_tokens": 300, "output_tokens": 50}


def out(result, is_error=False, code=0):
    print(json.dumps({"type": "result", "subtype": "error" if is_error else "success", "is_error": is_error,
                      "result": result, "session_id": session, "usage": usage}))
    sys.exit(code)


m = re.match(r"limit_on_(\d+)", scenario)
flag = log.with_suffix(".limited")
if m and calls == int(m.group(1)) and not flag.exists():
    flag.write_text("1")
    out("Claude AI usage limit reached|1796745600", is_error=True, code=1)
if scenario == "error":
    out("Something broke on the server.", is_error=True, code=1)
if msg.startswith("# Project Instructions"):
    out("I have read the instructions and am ready for the task.")
starter_copy = log.with_suffix(".starter")
if "TASK ID:" in msg:
    starter_copy.write_text(msg, encoding="utf-8")
correction = "did not end with a JSON block" in msg
if correction and scenario == "no_json_then_ok":
    msg = starter_copy.read_text(encoding="utf-8")
task = re.search(r"TSK_\d{4}", msg)
if scenario == "no_json" or (scenario == "no_json_then_ok" and not correction):
    out("Here is my handoff, without the JSON block.")
if scenario == "future_stamp":
    os.environ["FAKE_FUTURE"] = "1"


def im_output():
    """A plausible Input Manager handoff built from the package, like EP_0001's TSK_0001."""
    pkg = Path("package")
    eid = json.loads(next(pkg.glob("*_eid_v*.json")).read_text(encoding="utf-8"))
    ep = dict(eid["episode"])
    ast = re.search(r"AST: (AST_\d{4})", msg).group(1)
    tr = next(p for p in pkg.iterdir() if p.suffix == ".txt" and "starter" not in p.name)
    stamp = re.search(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+05:30", msg).group(0)
    if os.environ.get("FAKE_FUTURE"):
        stamp = "2099-01-01T10:00:00+05:30"
    prov = {"provenance_type": "USER_SUPPLIED", "created_by": "Input Manager", "created_at": stamp,
            "source_reference": f"{task.group(0)} task starter", "verification_reference": None, "notes": "Test reply."}
    ep.update(source_type="TRANSCRIPT", asset_ids=[ast])
    rec = {"asset_id": ast, "episode_id": ep["episode_id"], "object_version": 1, "asset_type": "TRANSCRIPT_FILE",
           "asset_role": "TRANSCRIPT_REFERENCE", "file_name": tr.name,
           "file_location": f"Podcast Brain/Episode Workspaces/{ep['episode_id']}/Original Transcript/{tr.name}",
           "file_format": "txt", "duration_ms": None, "resolution": None, "frame_rate": None, "audio_channels": None,
           "language": None, "availability_status": "AVAILABLE", "associated_asset_ids": [], "provenance": prov, "created_at": stamp}
    return {"task_id": task.group(0), "episode": ep, "source_assets": [rec],
            "record_actions": [{"object_id": ep["episode_id"], "action": "UPDATE", "based_on_object_version": ep["object_version"]},
                               {"object_id": ast, "action": "NEW"}]}


body = im_output() if "COMPONENT:\nInput Manager" in msg else {"task_id": task.group(0) if task else None}
out("# Handoff\n\nDone.\n\n```json\n" + json.dumps(body, ensure_ascii=False) + "\n```\n")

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
task = re.search(r"TSK_\d{4}", msg)
if scenario == "no_json":
    out("Here is my handoff, without the JSON block.")
out("# Handoff\n\nDone.\n\n```json\n" + json.dumps({"task_id": task.group(0) if task else None, "records": []}) + "\n```\n")

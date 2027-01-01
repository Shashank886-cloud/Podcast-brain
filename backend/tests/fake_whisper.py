"""Stands in for transcribe_worker.py in tests: same arguments, same progress lines, no model."""
import argparse
import json
import os
import sys
import time

p = argparse.ArgumentParser()
for a in ("--media", "--out", "--engine", "--model", "--language", "--prompt", "--pieces"):
    p.add_argument(a)
p.add_argument("--words", action="store_true")
a = p.parse_args()
scenario = os.environ.get("FAKE_WHISPER_SCENARIO", "ok")
if os.environ.get("FAKE_WHISPER_LOG"):
    with open(os.environ["FAKE_WHISPER_LOG"], "a") as fh:
        fh.write(json.dumps(vars(a), ensure_ascii=False) + "\n")


def say(stage, **kw):
    print(json.dumps({"stage": stage, **kw}), flush=True)


say("audio")
say("model", total=120.0)
if scenario == "offline":
    say("download")
    print("requests.exceptions.ConnectionError: Max retries exceeded with url: huggingface.co", file=sys.stderr)
    sys.exit(1)
for done in (0, 60, 120):
    say("listen", done=done, total=120.0)
    if scenario == "slow":
        time.sleep(30)
segs = [
    {"start": 0.0, "end": 4.2, "text": " तो फाइनली 2027 इज ऑलमोस्ट हियर।", "avg_logprob": -0.2, "no_speech_prob": 0.01, "compression_ratio": 1.2},
    {"start": 4.2, "end": 9.8, "text": " मैंने एक चीज नोटिस करी है।", "avg_logprob": -1.4, "no_speech_prob": 0.05, "compression_ratio": 1.3},
    {"start": 9.8, "end": 20.0, "text": " धन्यवाद", "avg_logprob": -1.6, "no_speech_prob": 0.9, "compression_ratio": 0.8},
    {"start": 20.0, "end": 22.0, "text": " हाँ", "avg_logprob": -0.3, "no_speech_prob": 0.1, "compression_ratio": 1.0},
    {"start": 22.0, "end": 24.0, "text": " हाँ", "avg_logprob": -0.3, "no_speech_prob": 0.1, "compression_ratio": 1.0},
    {"start": 24.0, "end": 26.0, "text": " हाँ", "avg_logprob": -0.3, "no_speech_prob": 0.1, "compression_ratio": 1.0},
]
if scenario == "silent":
    segs = []
with open(a.out, "w", encoding="utf-8") as fh:
    json.dump({"engine": a.engine, "model": a.model, "language": a.language, "prompt": a.prompt,
               "duration_seconds": 120.0, "elapsed_seconds": 3.0, "segments": segs}, fh, ensure_ascii=False)
say("finished")

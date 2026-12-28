"""Turn one episode video or audio file into timestamped text with Whisper, on this computer.

Run as its own process by app/transcribe.py, so a long transcription never slows the console and can be
stopped. It prints one JSON line per progress step on stdout and writes the result to --out.

Engines:
  * mlx: MLX Whisper, on the graphics chip of an Apple Silicon Mac (the fast path on a MacBook).
  * faster: faster-whisper, on an NVIDIA graphics card if there is one that works (gpu.py), else on the processor.
Neither needs an API key or uses a Claude plan. The model is downloaded once from Hugging Face and then
works offline.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time

SAMPLE_RATE = 16000


def say(stage: str, **kw):
    print(json.dumps({"stage": stage, **kw}, ensure_ascii=False), flush=True)


def load_audio(path: str):
    import numpy as np
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE),
                        "-f", "s16le", "-"], capture_output=True)
    if r.returncode != 0 or not r.stdout:
        raise SystemExit(f"FFmpeg could not read the sound in this file. {r.stderr.decode('utf-8', 'replace')[-300:]}")
    return np.frombuffer(r.stdout, np.int16).astype(np.float32) / 32768.0


def run_faster(audio, a, total):
    import gpu  # next to this file
    try:
        model = gpu.whisper(a.model, local_files_only=True)
    except Exception:
        say("download")
        model = gpu.whisper(a.model)
    try:
        return listen(model, audio, a, total)
    except RuntimeError as e:  # most likely the card ran out of memory: start over on the processor
        if model.model.device != "cuda":
            raise
        print(f"graphics card stopped, using the processor: {e}", file=sys.stderr)
        del model
        from faster_whisper import WhisperModel
        return listen(WhisperModel(a.model, **gpu.CPU), audio, a, total)


def listen(model, audio, a, total):
    say("listen", done=0, total=total)
    segs, info = model.transcribe(audio, language=a.language, initial_prompt=a.prompt or None, beam_size=5,
                                  condition_on_previous_text=False, vad_filter=True, word_timestamps=a.words)
    out = []
    for s in segs:
        out.append({"start": s.start, "end": s.end, "text": s.text, "avg_logprob": s.avg_logprob,
                    "no_speech_prob": s.no_speech_prob, "compression_ratio": s.compression_ratio,
                    **({"words": [{"start": w.start, "end": w.end, "word": w.word} for w in s.words or []]} if a.words else {})})
        say("listen", done=round(s.end, 1), total=total)
    return out


def run_mlx(audio, a, total):
    import mlx_whisper
    import mlx_whisper.transcribe as mt
    from huggingface_hub import snapshot_download
    try:
        snapshot_download(a.model, local_files_only=True)
    except Exception:
        say("download")
        snapshot_download(a.model)

    class Bar:  # stands in for tqdm so progress reaches the console
        def __init__(self, total=0, **_):
            self.total, self.n, self.last = total, 0, 0.0

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def update(self, k):
            self.n += k
            now = time.monotonic()
            if now - self.last > 1:
                self.last = now
                say("listen", done=round(self.n / 100, 1), total=total)  # 100 frames a second

    class Shim:
        tqdm = Bar

    mt.tqdm = Shim
    say("listen", done=0, total=total)
    r = mlx_whisper.transcribe(audio, path_or_hf_repo=a.model, language=a.language, initial_prompt=a.prompt or None,
                               condition_on_previous_text=False, verbose=False, word_timestamps=a.words)
    return [{k: s.get(k) for k in ("start", "end", "text", "avg_logprob", "no_speech_prob", "compression_ratio")
             + (("words",) if a.words else ())} for s in r.get("segments") or []]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--media", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--engine", choices=("mlx", "faster"), required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--language", default="hi")
    p.add_argument("--prompt", default="")
    p.add_argument("--words", action="store_true", help="also give each word's own start and end (for captions)")
    a = p.parse_args()
    t0 = time.monotonic()
    say("audio")
    audio = load_audio(a.media)
    total = round(len(audio) / SAMPLE_RATE, 1)
    say("model", total=total)
    segs = (run_mlx if a.engine == "mlx" else run_faster)(audio, a, total)
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump({"engine": a.engine, "model": a.model, "language": a.language, "prompt": a.prompt,
                   "duration_seconds": total, "elapsed_seconds": round(time.monotonic() - t0, 1),
                   "segments": segs}, fh, ensure_ascii=False, indent=1)
    say("finished")


if __name__ == "__main__":
    try:
        main()
    except SystemExit as e:
        if e.code not in (None, 0):
            say("error", message=str(e.code))
            sys.exit(1)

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


def pieces(audio, most: float) -> list[tuple[int, int]]:
    """The sound cut into pieces of at most this many seconds, each cut at the quietest point near its end. Whisper writes at most 224
    tokens for 30 seconds, and Hindi in Devanagari takes several per word: fast talk was cut off, and the rest of those 30 seconds was
    lost (Sharry Mann, clip 7, 2026-12-28: both of its best stories were missing)."""
    import numpy as np
    step = SAMPLE_RATE // 20
    n = len(audio)
    loud = np.array([float((audio[i:i + step] ** 2).mean()) for i in range(0, max(1, n - step), step)])
    loud = np.convolve(loud, np.ones(5) / 5, "same") if len(loud) >= 5 else loud
    out, at = [], 0
    while n - at > most * SAMPLE_RATE:
        lo, hi = int((at / SAMPLE_RATE + 0.55 * most) * 20), int((at / SAMPLE_RATE + most) * 20)
        cut = (lo + int(loud[lo:hi].argmin())) * step
        out.append((at, cut))
        at = cut
    return out + [(at, n)]


def by_piece(audio, a, total, hear) -> list[dict]:
    """hear(sound) for one piece after the other, with the times put back to those of the whole."""
    out = []
    say("listen", done=0, total=total)
    for x, y in pieces(audio, a.pieces):
        t, end = x / SAMPLE_RATE, y / SAMPLE_RATE
        for s in hear(audio[x:y]):
            s["start"], s["end"] = min(t + s["start"], end), min(t + s["end"], end)     # a short piece is padded to 30 seconds
            for w in s.get("words") or []:
                w["start"], w["end"] = t + w["start"], t + w["end"]
            out.append(s)
        say("listen", done=round(end, 1), total=total)
    return out


def fits(segments: list[dict]) -> float:
    """How well the words fit the sound (0 is best). The same few letters over and over fit nothing."""
    long = sum(s["end"] - s["start"] for s in segments)
    if long <= 0 or any((s.get("compression_ratio") or 0) > 2.4 for s in segments):
        return -9.0
    return sum((s.get("avg_logprob") or 0) * (s["end"] - s["start"]) for s in segments) / long


def in_its_language(english: float, hear) -> list[dict]:
    """One piece, heard in Hindi or in English. english: how sure Whisper is that it's English; hear(language) -> segments. An English guest heard as Hindi comes out as nonsense
    (Dean Graziosi, 2027-01-01), and Hinglish heard as English comes out TRANSLATED. Whisper calls Hinglish English too (93 to 100% sure, Ritu), so a piece that may be English is
    heard both ways, and the words that fit the sound better are kept."""
    hindi = hear("hi")
    if english < 0.6:
        return hindi
    other = hear("en")
    return other if fits(other) > fits(hindi) else hindi


def listen(model, audio, a, total):
    if a.pieces:
        whole = argparse.Namespace(**{**vars(a), "pieces": 0, "quiet": True})
        return by_piece(audio, a, total, lambda part: listen(model, part, whole, total))
    say = (lambda *_, **__: None) if getattr(a, "quiet", False) else globals()["say"]
    say("listen", done=0, total=total)

    def hear(language, **more) -> list[dict]:
        segs, _ = model.transcribe(audio, language=language, initial_prompt=a.prompt or None, beam_size=5,
                                   condition_on_previous_text=False, vad_filter=True, word_timestamps=a.words, **more)
        out = []
        for s in segs:
            out.append({"start": s.start, "end": s.end, "text": s.text, "avg_logprob": s.avg_logprob,
                        "no_speech_prob": s.no_speech_prob, "compression_ratio": s.compression_ratio,
                        **({"words": [{"start": w.start, "end": w.end, "word": w.word} for w in s.words or []]} if a.words else {})})
            say("listen", done=round(s.end, 1), total=total)
        return out
    if a.language != "auto":
        return hear(a.language)
    return in_its_language(dict(model.detect_language(audio)[2] or []).get("en", 0), hear)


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

    def hear(part, language=a.language) -> list[dict]:
        if language == "auto":                   # mlx doesn't say how sure it is
            return in_its_language(1.0, lambda one: hear(part, one))
        r = mlx_whisper.transcribe(part, path_or_hf_repo=a.model, language=language, initial_prompt=a.prompt or None,
                                   condition_on_previous_text=False, verbose=False, word_timestamps=a.words)
        return [{k: s.get(k) for k in ("start", "end", "text", "avg_logprob", "no_speech_prob", "compression_ratio")
                 + (("words",) if a.words else ())} for s in r.get("segments") or []]
    if a.pieces:
        Bar.update = lambda self, k: None        # by_piece says how far it is
        return by_piece(audio, a, total, hear)
    say("listen", done=0, total=total)
    return hear(audio)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--media", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--engine", choices=("mlx", "faster"), required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--language", default="hi")
    p.add_argument("--prompt", default="")
    p.add_argument("--words", action="store_true", help="also give each word's own start and end (for captions)")
    p.add_argument("--pieces", type=float, default=0, help="listen in pieces of at most this many seconds, so fast talk isn't cut off")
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

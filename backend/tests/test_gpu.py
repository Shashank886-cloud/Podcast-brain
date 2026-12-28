"""The graphics card is used when it works and never gets in the way when it doesn't."""
import subprocess
import sys
import types

import pytest

from app import gpu


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.delenv("PB_GPU", raising=False)
    asks = (gpu.speech, gpu.video)   # kept here: a test may put a stand-in over them
    for f in asks:
        f.cache_clear()
    yield
    for f in asks:
        f.cache_clear()


def fake_whisper(monkeypatch, fail_on_card):
    asked = []

    def model(name, **kw):
        asked.append(kw["device"])
        if kw["device"] == "cuda" and fail_on_card:
            raise RuntimeError(fail_on_card)
        return kw["device"]
    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=model))
    return asked


def test_encoder_follows_what_a_real_encode_says(monkeypatch):
    for code, codec in ((0, "h264_nvenc"), (1, "libx264")):
        gpu.video.cache_clear()
        monkeypatch.setattr(gpu.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, code))
        assert gpu.h264("medium", 18)[1] == codec
    assert gpu.h264("medium", 18) == ["-c:v", "libx264", "-preset", "medium", "-crf", "18"]


def test_off_switch(monkeypatch):
    monkeypatch.setenv("PB_GPU", "off")
    assert not gpu.video() and not gpu.speech()


def test_speech_uses_the_card_and_falls_back(monkeypatch):
    monkeypatch.setattr(gpu, "speech", lambda: True)
    asked = fake_whisper(monkeypatch, None)
    assert gpu.whisper("m") == "cuda" and asked == ["cuda"]
    asked = fake_whisper(monkeypatch, "CUDA failed with error out of memory")
    assert gpu.whisper("m") == "cpu" and asked == ["cuda", "cpu"]


def test_a_missing_model_is_not_taken_for_a_broken_card(monkeypatch):
    monkeypatch.setattr(gpu, "speech", lambda: True)
    asked = fake_whisper(monkeypatch, "model is not in the local cache")
    with pytest.raises(RuntimeError):
        gpu.whisper("m", local_files_only=True)
    assert asked == ["cuda"]

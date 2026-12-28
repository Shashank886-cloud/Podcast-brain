"""Fast talk is listened to in short pieces (app/transcribe_worker.py, --pieces): Whisper writes at most 224 tokens for 30 seconds, and
the rest of those 30 seconds was lost (Sharry Mann, clip 7, 2026-12-28)."""
from types import SimpleNamespace

import numpy as np

from app import transcribe_worker as tw

RATE = tw.SAMPLE_RATE


def _sound(seconds, quiet=()):
    a = np.full(int(seconds * RATE), 0.5, dtype=np.float32)
    for s in quiet:
        a[int(s * RATE):int((s + 0.4) * RATE)] = 0
    return a


def test_pieces_are_cut_where_it_is_quiet_and_nothing_is_lost():
    cuts = tw.pieces(_sound(30, quiet=(9.0, 18.5)), 12)
    assert cuts[0][0] == 0 and cuts[-1][1] == 30 * RATE
    assert all(a[1] == b[0] for a, b in zip(cuts, cuts[1:])) and all(y - x <= 12 * RATE for x, y in cuts)
    assert 9.0 <= cuts[0][1] / RATE <= 9.4 and 18.5 <= cuts[1][1] / RATE <= 18.9
    assert tw.pieces(_sound(5), 12) == [(0, 5 * RATE)]


def test_times_are_those_of_the_whole_clip(capsys):
    a = SimpleNamespace(pieces=12)
    got = tw.by_piece(_sound(30, quiet=(9.0, 18.5)), a, 30.0, lambda part: [{"start": 1.0, "end": 30.0, "text": "x", "words": [{"start": 1.0, "end": 2.0}]}])
    assert len(got) == 3 and got[0]["start"] == 1.0 and 10.0 <= got[1]["start"] <= 10.4 and got[-1]["end"] == 30.0
    assert all(s["end"] <= 30.0 for s in got) and got[1]["words"][0]["start"] == got[1]["start"]

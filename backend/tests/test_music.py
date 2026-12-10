"""Reels get background music from the show's Music Library (Shashank, 2026-12-10)."""
from app import music


def test_the_cut_is_told_to_use_one_of_the_librarys_tracks(tmp_path, monkeypatch):
    monkeypatch.setattr(music, "folder", lambda: tmp_path)
    assert music.on()
    (tmp_path / "calm piano.mp3").write_bytes(b"not really audio")
    (tmp_path / "notes.txt").write_text("x")
    text = music.instructions()
    assert "calm piano.mp3" in text and "notes.txt" not in text and "ducked" in text


def test_a_track_can_be_added_from_the_to_do(client, tmp_path, monkeypatch):
    monkeypatch.setattr(music, "folder", lambda: tmp_path)
    r = client.post("/api/music?name=Calm%20Piano.mp3", content=b"abc")
    assert r.status_code == 200 and (tmp_path / "Calm_Piano.mp3").exists() or any(tmp_path.glob("Calm*.mp3"))
    assert client.post("/api/music?name=virus.exe", content=b"abc").status_code == 400

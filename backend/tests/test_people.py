"""Who is on the show: the host is always the same; the guest is typed per episode and used by Claude and Simple mode."""
import pytest

from app import store


@pytest.fixture(autouse=True)
def own_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("PB_SETTINGS", str(tmp_path / "settings.json"))


def _two_speaker_draft():
    """An episode in the copied workspace with one draft transcript and two speakers (Dean, on this computer)."""
    for ep in store.list_episode_ids() if hasattr(store, "list_episode_ids") else ["EP_0003"]:
        try:
            eid = store.load_eid(ep)
        except Exception:  # noqa: BLE001
            continue
        drafts = [t for t in eid.get("transcript_versions") or [] if t.get("version_status") == "DRAFT"]
        if len(drafts) == 1 and len(eid.get("speakers") or []) == 2:
            return ep, eid
    pytest.skip("no episode waiting for transcript acceptance with two speakers in this workspace")


def test_host_is_himeesh_and_the_guest_is_saved_per_episode(client):
    r = client.get("/api/episodes/EP_0001/people").json()
    assert (r["host"], r["guest"]) == ("Himeesh", "")
    r = client.put("/api/episodes/EP_0001/people", json={"guest": "  Ritu Agarwal "})
    assert r.status_code == 200 and r.json()["guest"] == "Ritu Agarwal"
    from app.engine import settings
    assert settings.people_for("EP_0099") == {"host": "Himeesh", "guest": ""}
    assert client.put("/api/episodes/EP_9999/people", json={"guest": "X"}).status_code == 404


def test_claude_is_told_the_host_and_the_guest(client):
    from app.engine import packages
    t = packages._known_speakers("EP_0001")
    assert "host of every episode of this podcast is Himeesh" in t and "has not been supplied" in t
    client.put("/api/episodes/EP_0001/people", json={"guest": "Ritu Agarwal"})
    assert "The guest of this episode is Ritu Agarwal (role GUEST)" in packages._known_speakers("EP_0001")


def test_simple_mode_names_both_speakers_and_accepts_the_transcript(client):
    ep, eid = _two_speaker_draft()
    spk = client.get(f"/api/episodes/{ep}/people").json()["speakers"]
    assert len(spk) == 2 and all(s["sample"] for s in spk)
    host_id = next((s["speaker_id"] for s in spk if s["claude_thinks"] == "host"), spk[0]["speaker_id"])
    assert client.post(f"/api/episodes/{ep}/transcript-acceptance/simple", json={"guest": "", "host_speaker_id": host_id}).status_code == 400
    r = client.post(f"/api/episodes/{ep}/transcript-acceptance/simple", json={"guest": "Dean Graziosi", "host_speaker_id": host_id})
    assert r.status_code == 200, r.text
    after = store.load_eid(ep)
    names = {s["speaker_id"]: (s["display_name"], s["identification_status"]) for s in after["speakers"]}
    assert names[host_id] == ("Himeesh", "IDENTIFIED")
    assert ("Dean Graziosi", "IDENTIFIED") in names.values()
    assert not [t for t in after["transcript_versions"] if t.get("version_status") == "DRAFT"]
    # nothing left to accept: a second click is refused, not repeated
    assert client.post(f"/api/episodes/{ep}/transcript-acceptance/simple", json={"guest": "Dean Graziosi", "host_speaker_id": host_id}).status_code == 400

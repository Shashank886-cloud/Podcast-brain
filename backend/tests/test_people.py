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


def test_the_voice_asking_the_questions_is_the_host_and_unclear_cases_are_asked():
    from app import transcript_accept as t
    assert t._is_question("What's your why?") and t._is_question("why do you do it")
    assert not t._is_question("It was hard, right?") and not t._is_question("I sold firewood.")


def test_names_the_wrong_way_round_are_flagged_and_swapped(client):
    """Runs after the acceptance test above: name the answering voice Himeesh on purpose, then swap."""
    ep = "EP_0003"
    eid = store.load_eid(ep)
    if len(eid.get("speakers") or []) != 2 or not all(s.get("identification_status") == "IDENTIFIED" for s in eid["speakers"]):
        pytest.skip("needs an episode with two named speakers")
    talk = client.get(f"/api/episodes/{ep}/people").json()["speakers"]
    asker = next((s for s in talk if s["claude_thinks"] == "host"), None)
    if not asker:
        pytest.skip("the questions don't point to one voice in this transcript")
    def names():
        return {s["speaker_id"]: s["display_name"] for s in store.load_eid(ep)["speakers"]}

    if asker["label"] == "Himeesh":
        assert client.post(f"/api/episodes/{ep}/speakers/swap", json={"expect": names()}).status_code == 200
    jobs = client.get(f"/api/episodes/{ep}/todo").json()["jobs"]
    assert any(j["id"] == "speakers" and j["action"] == {"type": "swap"} for j in jobs)
    seen = names()
    assert client.post(f"/api/episodes/{ep}/speakers/swap", json={"expect": seen}).status_code == 200
    assert names()[asker["speaker_id"]] == "Himeesh"
    # a second click from a page that still shows the old names does nothing
    assert client.post(f"/api/episodes/{ep}/speakers/swap", json={"expect": seen}).status_code == 400
    assert client.post(f"/api/episodes/{ep}/speakers/swap").status_code == 400
    assert names()[asker["speaker_id"]] == "Himeesh"
    assert not any(j["id"] == "speakers" for j in client.get(f"/api/episodes/{ep}/todo").json()["jobs"])


def test_a_task_can_be_set_aside_only_when_it_is_not_talking_to_claude(client, tmp_path, monkeypatch):
    from app.engine import runner
    monkeypatch.setitem(runner._runs, "zz1", {"run_id": "zz1", "episode_id": "EP_0001", "status": "running", "log": []})
    monkeypatch.setattr(runner, "_save", lambda r: None)
    assert client.post("/api/episodes/EP_0001/engine/runs/zz1/discard", json={"reason": "names swapped"}).status_code == 400
    runner._runs["zz1"]["status"] = "replied"
    assert client.post("/api/episodes/EP_0001/engine/runs/zz1/discard", json={}).status_code == 400
    r = client.post("/api/episodes/EP_0001/engine/runs/zz1/discard", json={"reason": "names swapped"})
    assert r.status_code == 200 and r.json()["status"] == "discarded"


def test_guest_claims_are_not_fact_checked_when_the_editor_says_so(client):
    """Shashank: anything the guest says is the guest's own view and content for the show."""
    from app.engine import packages, plan, settings
    eid = {"speakers": [{"speaker_id": "SPK_1", "display_name": "Himeesh", "identification_status": "IDENTIFIED"},
                        {"speaker_id": "SPK_2", "display_name": "Dean Graziosi", "identification_status": "IDENTIFIED"}]}
    guest, host, nobody = {"speaker_id": "SPK_2"}, {"speaker_id": "SPK_1"}, {"speaker_id": None}
    assert not settings.skips_fact_check("EP_0001", eid, guest)  # default: everything is checked
    assert packages._guest_claims("EP_0001", eid) == ""
    assert client.put("/api/settings", json={"fact_check": "sometimes"}).status_code == 400
    assert client.put("/api/settings", json={"fact_check": "not_guest"}).status_code == 200
    assert settings.skips_fact_check("EP_0001", eid, guest)
    assert not settings.skips_fact_check("EP_0001", eid, host) and not settings.skips_fact_check("EP_0001", eid, nobody)
    note = packages._guest_claims("EP_0001", eid)
    assert "Dean Graziosi" in note and "attributed to the guest" in note and "Himeesh makes are checked" in note
    # on the real Dean copy, no fact-check step is planned for the guest's claims
    ep = "EP_0003"
    real = store.load_eid(ep)
    if any(s.get("identification_status") == "IDENTIFIED" for s in real.get("speakers") or []):
        steps = plan.plan(ep)["steps"]
        guest_ids = {c["claim_id"] for c in real.get("factual_claims") or [] if settings.skips_fact_check(ep, real, c)}
        assert not any(set((s.get("targets") or {}).get("claim_ids") or []) & guest_ids for s in steps if s["kind"] == "VERIFY")

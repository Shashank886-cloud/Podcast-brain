"""Simple mode's to-do list: plain sentences, built only from what the inbox and pipeline say."""
import re

from conftest import tree_hashes

EP = "EP_0001"
CODE = re.compile(r"\b(?:REL|CAR|CMP|QTV|CLM|SFL|SPK|OPP|TSK)_\d{4}\b|\bDEF-\d+")


def test_todo_lists_the_jobs_in_plain_words(client):
    t = client.get(f"/api/episodes/{EP}/todo").json()
    assert t["name"] == "Ritu Agarwal episode"
    titles = [j["title"] for j in t["jobs"]]
    assert titles[0] == "Add the episode audio or video"
    assert "Approve reel 1 for making and posting" in titles
    assert "Approve carousel 1 for posting" in titles
    assert "Pick and approve the quote card (5 versions)" in titles
    assert "Say yes or no to 15 post ideas" in titles
    # red jobs come first
    tones = [j["tone"] for j in t["jobs"]]
    assert tones == sorted(tones, key=["red", "amber", "green"].index)
    assert t["counts"] == {"red": tones.count("red"), "amber": tones.count("amber"), "done": len(t["done"])}


def test_titles_and_reasons_carry_no_codes(client):
    for j in client.get(f"/api/episodes/{EP}/todo").json()["jobs"]:
        assert not CODE.search(j["title"]), j["title"]
        assert not CODE.search(j["why"]), j["why"]


def test_codes_stay_available_for_expert_mode(client):
    jobs = {j["id"]: j for j in client.get(f"/api/episodes/{EP}/todo").json()["jobs"]}
    reel = jobs["approve-REL_0001"]
    assert reel["codes"] == ["REL_0001"]
    assert "REL_0001" in reel["details"]
    assert [b["kind"] for b in reel["action"]["buttons"]] == ["PRODUCTION", "PUBLICATION"]
    assert "31:03" in reel["why"]


def test_accepted_known_error_is_not_a_job(client):
    ids = [j["id"] for j in client.get(f"/api/episodes/{EP}/todo").json()["jobs"]]
    assert not any(i.startswith("check-") for i in ids)


def test_todo_changes_nothing(client, scratch_ws):
    before = tree_hashes(scratch_ws)
    client.get(f"/api/episodes/{EP}/todo")
    assert tree_hashes(scratch_ws) == before


def test_a_recording_on_this_computer_is_not_asked_for_again(client, scratch_ws):
    """The recording is imported but not yet registered: ask Claude to file it, not the team to add it."""
    media_dir = scratch_ws / "Podcast Brain" / "Episode Workspaces" / EP / "Source Media"
    media_dir.mkdir(parents=True, exist_ok=True)
    video = media_dir / "episode.mp4"
    video.write_bytes(b"not really a video")
    try:
        jobs = {j["id"]: j for j in client.get(f"/api/episodes/{EP}/todo").json()["jobs"]}
        assert "audio" not in jobs
        reg = jobs["register"]
        assert reg["title"] == "Let Claude file the recording"
        assert reg["tone"] == "amber"
        assert reg["action"] == {"type": "link", "to": "run", "label": "Open Run"}
        assert "episode.mp4" in reg["details"]
    finally:
        video.unlink()
    jobs = {j["id"] for j in client.get(f"/api/episodes/{EP}/todo").json()["jobs"]}
    assert "audio" in jobs and "register" not in jobs

"""Part 2 of the simpler console: the one-piece review and Ask for changes."""
import shutil

import pytest
from fastapi.testclient import TestClient

from conftest import REAL_WS, tree_hashes

EP = "EP_0001"


@pytest.fixture()
def api(tmp_path, monkeypatch):
    dst = tmp_path / "Podcast_Brain_Workspace"
    shutil.copytree(REAL_WS, dst, ignore=shutil.ignore_patterns("__pycache__"))
    monkeypatch.setenv("PB_WORKSPACE", str(dst))
    from app.main import app
    return TestClient(app), dst


def test_review_explains_a_reel_in_plain_words(api):
    client, ws = api
    before = tree_hashes(ws)
    r = client.get(f"/api/episodes/{EP}/review/REL_0001").json()
    assert r["name"] == "Reel 1" and r["when"] == "31:03 to about 33:50"
    assert [n["label"] for n in r["needs"]] == ["OK to make", "OK to post"]
    assert len(r["claims"]) == 5 and all(c["tone"] == "green" for c in r["claims"])
    assert r["claims"][0]["verdict"].startswith("Fine to post as Ritu Agarwal's own view")
    assert "It passed its quality check, with small notes." in r["checks"]
    assert client.get(f"/api/episodes/{EP}/review/first").json()["id"] == "REL_0001"
    assert client.get(f"/api/episodes/{EP}/review/REL_9999").status_code == 404
    assert tree_hashes(ws) == before


def test_carousel_review_lists_its_slides(api):
    client, _ = api
    r = client.get(f"/api/episodes/{EP}/review/CAR_0001").json()
    assert r["slides"] and "**" not in r["slides"][0]["headline"]
    assert r["summary"].startswith("Ritu Agarwal's way out")


def test_ask_for_changes_plans_a_revision_with_the_editors_words(api):
    client, ws = api
    from app.engine import dryrun, plan
    assert plan.plan(EP)["gates"][0]["kind"] == "WRAPPED_UP"
    bad = client.post(f"/api/episodes/{EP}/change-requests", json={"object_id": "REL_0001", "text": "no"})
    assert bad.status_code == 400
    ok = client.post(f"/api/episodes/{EP}/change-requests",
                     json={"object_id": "REL_0001", "text": "Start two seconds later | she is mid-sentence."}).json()
    assert ok["object_version"] == 3
    log = (ws / "Podcast Brain/Episode Workspaces/EP_0001/Human Decisions and Approvals/decision_log.md").read_text(encoding="utf-8")
    assert "Change request: REL_0001 v3: Start two seconds later \\| she is mid-sentence." in log
    p = plan.plan(EP)
    assert p["next"]["kind"] == "REVISION" and p["next"]["targets"]["change_request"] == "Start two seconds later | she is mid-sentence."
    r = dryrun.dry_run(EP, p["next"])
    assert r["ok"] and "«Start two seconds later | she is mid-sentence.»" in r["starter"]
    t = client.get(f"/api/episodes/{EP}/todo").json()
    assert not any(j["id"] == "approve-REL_0001" for j in t["jobs"])
    assert t["working"][0]["id"] == "REL_0001"
    assert client.get(f"/api/episodes/{EP}/review/REL_0001").json()["asked"].startswith("Start two seconds later")

"""Deleting an episode from the home page moves it to Deleted Episodes, where it can be restored or deleted for good."""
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
    monkeypatch.setenv("PB_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("PB_SETTINGS", str(tmp_path / "settings.json"))
    from app.main import app
    return TestClient(app), dst


def test_delete_then_restore_puts_it_back_exactly(api):
    client, ws = api
    epdir = ws / "Podcast Brain" / "Episode Workspaces" / EP
    before = tree_hashes(epdir)
    r = client.post(f"/api/episodes/{EP}/delete").json()
    assert r["ok"] and r["name"] == "Ritu Agarwal episode" and "Recently deleted" in r["message"]
    assert not epdir.exists() and (ws / "Podcast Brain" / "Deleted Episodes" / EP).is_dir()
    assert all(e["episode_id"] != EP for e in client.get("/api/episodes").json())
    assert client.get(f"/api/episodes/{EP}").status_code == 404
    [d] = client.get("/api/deleted-episodes").json()
    assert d["episode_id"] == EP and d["name"] == "Ritu Agarwal episode" and d["deleted_at"]
    assert "deleted in the Operator Console" in (ws / "Podcast Brain" / "Workspace History.md").read_text()

    r = client.post(f"/api/deleted-episodes/{EP}/restore").json()
    assert r["ok"] and tree_hashes(epdir) == before
    assert client.get("/api/deleted-episodes").json() == []
    assert any(e["episode_id"] == EP for e in client.get("/api/episodes").json())


def test_delete_for_good_needs_the_episode_named(api):
    client, ws = api
    client.post(f"/api/episodes/{EP}/delete")
    bad = client.post(f"/api/deleted-episodes/{EP}/erase", json={"confirm": "EP_0002"})
    assert bad.status_code == 400 and (ws / "Podcast Brain" / "Deleted Episodes" / EP).is_dir()
    r = client.post(f"/api/deleted-episodes/{EP}/erase", json={"confirm": EP}).json()
    assert r["ok"] and not (ws / "Podcast Brain" / "Deleted Episodes" / EP).exists()
    assert client.post(f"/api/deleted-episodes/{EP}/restore").status_code == 400
    # The number stays used: the ID ledger is not touched.
    assert "EP" in (ws / "Podcast Brain" / "id_ledger" / "next_free.csv").read_text()


def test_an_episode_claude_is_working_on_cannot_be_deleted(api, monkeypatch):
    client, ws = api
    from app.engine import auto
    monkeypatch.setattr(auto, "state", lambda ep: {"on": True})
    r = client.post(f"/api/episodes/{EP}/delete")
    assert r.status_code == 400 and "Pause it" in r.json()["detail"]
    assert (ws / "Podcast Brain" / "Episode Workspaces" / EP).is_dir()
    assert client.post("/api/episodes/EP_0042/delete").status_code == 400
    assert client.post("/api/episodes/..%2F..%2Fx/delete").status_code in (400, 404, 405)

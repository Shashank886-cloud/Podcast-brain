"""New episode: preview then confirm, on a fresh scratch copy."""
import json
import shutil

import pytest
from fastapi.testclient import TestClient

from conftest import REAL_WS


@pytest.fixture()
def client(tmp_path, monkeypatch):
    ws = tmp_path / "Podcast_Brain_Workspace"
    shutil.copytree(REAL_WS, ws, ignore=shutil.ignore_patterns("__pycache__"))
    monkeypatch.setenv("PB_WORKSPACE", str(ws))
    from app.main import app
    c = TestClient(app)
    c.ws = ws
    return c


def test_preview_writes_nothing_then_confirm_creates_episode(client):
    before = (client.ws / "WORKSPACE_MANIFEST.json").read_text()
    pv = client.post("/api/new-episode/preview", json={"title": "Test episode", "podcast": "Himeesh"}).json()
    assert pv["episode_id"] == "EP_0002"
    assert (client.ws / "WORKSPACE_MANIFEST.json").read_text() == before
    assert not (client.ws / "Podcast Brain/Episode Workspaces/EP_0002").exists()
    res = client.post("/api/new-episode/confirm", json={"preview_id": pv["preview_id"]}).json()
    assert res["ok"], res
    assert res["episode_id"] == "EP_0002"
    eps = [e["episode_id"] for e in client.get("/api/episodes").json()]
    assert eps == ["EP_0001", "EP_0002"]
    eid = client.get("/api/episodes/EP_0002/eid").json()
    assert eid["episode"]["episode_title"] == "Test episode"
    assert eid["activity_log"][0]["timestamp"].endswith("+05:30")
    m = json.loads((client.ws / "WORKSPACE_MANIFEST.json").read_text())
    assert m["revision"] == 40 and m["recorded_at"].endswith("+05:30")
    # every screen still loads for the empty episode
    for path in ("", "/pipeline", "/validation", "/inbox", "/imports", "/tasks"):
        r = client.get(f"/api/episodes/EP_0002{path}")
        assert r.status_code == 200, (path, r.text)
    # a preview is used once
    again = client.post("/api/new-episode/confirm", json={"preview_id": pv["preview_id"]})
    assert again.status_code == 400


def test_title_required(client):
    r = client.post("/api/new-episode/preview", json={"title": "  "})
    assert r.status_code == 400 and "working title" in r.json()["detail"]

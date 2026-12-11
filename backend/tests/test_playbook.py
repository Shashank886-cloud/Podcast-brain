"""The show's reel playbook: editable in Settings, read by Claude when it finds ideas, plans reels and checks them."""
import pytest

from app import playbook, store
from app.engine import packages, plan


@pytest.fixture(autouse=True)
def own_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("PB_SETTINGS", str(tmp_path / "settings.json"))


def test_starts_with_the_approved_playbook_and_saves_and_resets(client):
    r = client.get("/api/playbook").json()
    assert r["edited"] is False and r["text"].startswith("# Our reel playbook") and "Context comes first" in r["text"]
    assert client.put("/api/playbook", json={"text": "   "}).status_code == 400
    r = client.put("/api/playbook", json={"text": "# Ours\n\nReels under 45 seconds."})
    assert r.status_code == 200 and r.json()["edited"] is True
    assert client.get("/api/playbook").json()["text"] == "# Ours\n\nReels under 45 seconds."
    assert "Reels under 45 seconds." in playbook.for_claude("reel")
    r = client.post("/api/playbook/reset").json()
    assert r["edited"] is False and r["text"].startswith("# Our reel playbook")


def test_learns_from_the_editors_reel_decisions(client):
    got = playbook.learned(["EP_0001"])
    kinds = {x["kind"] for x in got}
    assert {"picked", "declined", "not_reel", "approved"} <= kinds or {"picked", "not_reel", "approved"} <= kinds
    assert any(x["kind"] == "picked" for x in got)
    assert all("(Set up by the console" not in x["text"] for x in got)
    assert "What the editor decided about reels before" in playbook.for_claude("discovery")


def _eid():
    return store.load_eid("EP_0001")


def test_discovery_and_reel_planning_read_the_playbook(client):
    eid = _eid()
    d = packages.build("EP_0001", plan.Step("DISCOVERY", "Content Intelligence", "Find ideas", "", {}), eid)
    assert "THE SHOW'S REEL PLAYBOOK" in d.values["EDITORIAL CONFIGURATION"]
    opp = next(o for o in eid["content_opportunities"] if "REEL" in [f["format"] for f in o.get("format_recommendations") or []])
    r = packages.build("EP_0001", plan.Step("DEVELOP", "Reel Intelligence", "Plan a reel", "", {"format": "REEL", "opportunity_id": opp["opportunity_id"]}), eid)
    assert "THE SHOW'S REEL PLAYBOOK" in r.values["OPERATOR INSTRUCTIONS"]
    assert "reel playbook" in r.values["OPERATOR CONFIGURATION"]
    c = packages.build("EP_0001", plan.Step("DEVELOP", "Carousel Intelligence", "Plan a carousel", "", {"format": "CAROUSEL", "opportunity_id": opp["opportunity_id"]}), eid)
    assert "REEL PLAYBOOK" not in c.values["OPERATOR INSTRUCTIONS"]


def test_the_editorial_check_of_a_reel_reads_the_playbook(client):
    eid = _eid()
    rel = eid["reels"][0]
    q = packages.build("EP_0001", plan.Step("QC", "Quality Control", "Check", "", {"object_id": rel["reel_id"], "object_type": "REEL",
                       "object_version": rel["object_version"], "stage": "INITIAL"}), eid)
    assert "THE SHOW'S REEL PLAYBOOK" in q.values["OPERATOR INSTRUCTIONS"]

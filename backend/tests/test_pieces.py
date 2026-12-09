"""How much to make: the editor's per-episode limits on ideas and pieces."""
from types import SimpleNamespace

import pytest

EP = "EP_0001"


@pytest.fixture(autouse=True)
def own_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("PB_SETTINGS", str(tmp_path / "settings.json"))


def test_limits_round_trip_and_default_to_no_limit(client):
    assert client.get(f"/api/episodes/{EP}/pieces").json()["limits"] == {
        "ideas": 0, "REEL": 0, "CAROUSEL": 0, "COMPILATION": 0, "QUOTE": 0}
    r = client.put(f"/api/episodes/{EP}/pieces", json={"limits": {"ideas": 8, "REEL": 2}})
    assert r.status_code == 200
    assert r.json()["limits"] == {"ideas": 8, "REEL": 2, "CAROUSEL": 0, "COMPILATION": 0, "QUOTE": 0}
    # another episode keeps no limit
    from app.engine import settings
    assert settings.pieces_for("EP_0099")["REEL"] == 0


def test_bad_limits_are_refused(client):
    assert client.put(f"/api/episodes/{EP}/pieces", json={"limits": {"PODCAST": 1}}).status_code == 400
    assert client.put(f"/api/episodes/{EP}/pieces", json={"limits": {"REEL": -1}}).status_code == 400
    assert client.put(f"/api/episodes/{EP}/pieces", json={"limits": {"REEL": "two"}}).status_code == 400
    assert client.put("/api/episodes/EP_9999/pieces", json={"limits": {"REEL": 1}}).status_code == 404


def test_idea_limit_goes_to_discovery_as_the_editors_instruction(client):
    from app.engine import packages
    assert packages._idea_limit(EP) == ""
    client.put(f"/api/episodes/{EP}/pieces", json={"limits": {"ideas": 6}})
    text = packages._idea_limit(EP)
    assert "Editor's instruction" in text and "at most 6 content opportunities" in text
    assert "never invent" in text


def _builder(selected):
    approvals = [{"approval_type": "EDITORIAL", "approval_status": "APPROVED", "object_id": oid,
                  "conditions": [f"Develop only these format recommendations: {', '.join(f)}"]} for oid, f in selected.items()]
    return SimpleNamespace(ep=EP, eid={"approvals": approvals})


def test_shortlist_counts_earlier_picks_against_the_limit(client):
    from app import actions
    client.put(f"/api/episodes/{EP}/pieces", json={"limits": {"REEL": 2}})
    b = _builder({"OPP_0001": ["REEL"]})
    actions._check_piece_limits(b, [{"opportunity_id": "OPP_0002", "decision": "SELECT", "formats": ["REEL", "CAROUSEL"]}])
    with pytest.raises(actions.ActionError) as e:
        actions._check_piece_limits(b, [
            {"opportunity_id": "OPP_0002", "decision": "SELECT", "formats": ["REEL"]},
            {"opportunity_id": "OPP_0003", "decision": "SELECT", "formats": ["REEL"]}])
    assert "at most 2 reels" in str(e.value) and "would make 3" in str(e.value)
    # declines and unlimited formats never count
    actions._check_piece_limits(b, [{"opportunity_id": "OPP_0004", "decision": "DECLINE"},
                                    {"opportunity_id": "OPP_0005", "decision": "SELECT", "formats": ["QUOTE"] }])


def test_one_piece_limit_reads_naturally(client):
    from app import actions
    client.put(f"/api/episodes/{EP}/pieces", json={"limits": {"QUOTE": 1}})
    with pytest.raises(actions.ActionError) as e:
        actions._check_piece_limits(_builder({"OPP_0001": ["QUOTE"]}),
                                    [{"opportunity_id": "OPP_0002", "decision": "SELECT", "formats": ["QUOTE"]}])
    assert "at most 1 quote card," in str(e.value)

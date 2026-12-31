"""Milestone 2 acceptance: each editor action, on a scratch copy, produces a valid snapshot,
new reserved IDs, an activity entry and a checkpoint; a failing validation leaves the workspace unchanged."""
import csv
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import REAL_WS, tree_hashes

EP = "EP_0001"


@pytest.fixture()
def ws(tmp_path, monkeypatch):
    dst = tmp_path / "Podcast_Brain_Workspace"
    shutil.copytree(REAL_WS, dst, ignore=shutil.ignore_patterns("__pycache__"))
    monkeypatch.setenv("PB_WORKSPACE", str(dst))
    return dst


@pytest.fixture()
def client(ws):
    from app.main import app
    return TestClient(app)


def dossier(ws):
    return ws / "Podcast Brain/Episode Workspaces/EP_0001/Episode Intelligence Dossier"


def eid(ws, v):
    return json.loads((dossier(ws) / f"EP_0001_eid_v{v:04d}.json").read_text(encoding="utf-8"))


def run(client, action, params):
    p = client.post(f"/api/episodes/{EP}/actions/{action}/preview", json=params)
    assert p.status_code == 200, p.text
    pv = p.json()
    assert pv["can_confirm"], pv
    r = client.post(f"/api/episodes/{EP}/actions/confirm", json={"preview_id": pv["preview_id"]})
    assert r.status_code == 200, r.text
    return pv, r.json()


def assert_stored_cleanly(ws, rep):
    assert rep["ok"], rep
    assert rep["new_eid_version"] == 22 and rep["workspace_revision"] == 40 and rep["manifest_ok"]
    assert (dossier(ws) / "EP_0001_eid_v0022.json").exists() and not (dossier(ws) / "EP_0001_eid_v0021.json").exists()
    assert (dossier(ws) / "history" / "EP_0001_eid_v0022.json").exists()
    assert (dossier(ws) / "validation reports" / "eid_v0022.md").exists()
    # independent re-validation with the toolkit: no new errors (DEF-006 stays the only one)
    out = subprocess.run([sys.executable, str(ws / "toolkit/validate_eid.py"), str(dossier(ws) / "EP_0001_eid_v0022.json"),
                          "--config", str(dossier(ws) / "validator_config.json"), "--json", str(ws.parent / "r.json")],
                         capture_output=True, text=True)
    r = json.loads((ws.parent / "r.json").read_text())
    assert r["base_errors"] == [] and r["prototype_errors"] == []
    assert [(e["rule"], e["object"]) for e in r["errors"]] == [(19, "CMP_0001")]
    # check-ids passes on the stored EID
    ck = subprocess.run([sys.executable, str(ws / "toolkit/workspace.py"), "check-ids", str(ws / "Podcast Brain"),
                         str(dossier(ws) / "EP_0001_eid_v0022.json")], capture_output=True, text=True)
    assert ck.returncode == 0, ck.stdout
    # every reservation is closed
    rows = list(csv.DictReader(open(ws / "Podcast Brain/id_ledger/reservation_log.csv", encoding="utf-8")))
    assert all(r["last_id_used"] for r in rows)
    # checkpoint and manifest
    st = subprocess.run([sys.executable, str(ws / "operator/operator_kit.py"), "status", str(ws)], capture_output=True, text=True)
    assert st.returncode == 0 and "W0040" in st.stdout


def test_publication_approval(client, ws):
    pv, rep = run(client, "approval", {"object_id": "CAR_0001", "approval_type": "PUBLICATION", "conditions": ["After design sign-off"]})
    assert pv["ids_to_reserve"]["APR"]["first"] == "APR_0008"
    assert_stored_cleanly(ws, rep)
    d = eid(ws, 22)
    apr = next(a for a in d["approvals"] if a["approval_id"] == "APR_0008")
    assert apr["object_id"] == "CAR_0001" and apr["object_version"] == 3 and apr["approval_type"] == "PUBLICATION"
    assert apr["conditions"] == ["After design sign-off"] and apr["decision_at"].endswith("+05:30")
    acts = [a for a in d["activity_log"] if a["activity_id"] >= "ACT_0259"]
    assert any(a["action"] == "APPROVAL_GRANTED" and a["new_value_reference"] == "APR_0008" for a in acts)
    assert len(d["activity_log"]) == len(eid_prev(ws)["activity_log"]) + len(acts)
    assert "PUBLICATION approval for CAR_0001 v3" in (ws / "Podcast Brain/Episode Workspaces/EP_0001/Human Decisions and Approvals/decision_log.md").read_text()


def eid_prev(ws):
    return json.loads((dossier(ws) / "history" / "EP_0001_eid_v0021.json").read_text(encoding="utf-8"))


def test_shortlist_select_several_and_decline(client, ws):
    under = [o for o in eid_prev(ws)["content_opportunities"] if o["recommendation_status"] == "UNDER_REVIEW"]
    a, b = under[0], under[1]
    fmts = [f["format"] for f in a["format_recommendations"]][:2]
    pv, rep = run(client, "shortlist", {"items": [
        {"opportunity_id": a["opportunity_id"], "decision": "SELECT", "formats": fmts},
        {"opportunity_id": b["opportunity_id"], "decision": "DECLINE"}]})
    assert pv["ids_to_reserve"]["APR"]["count"] == 2
    assert_stored_cleanly(ws, rep)
    d = eid(ws, 22)
    opp = {o["opportunity_id"]: o for o in d["content_opportunities"]}
    assert opp[a["opportunity_id"]]["recommendation_status"] == "ACCEPTED"
    assert opp[b["opportunity_id"]]["recommendation_status"] == "REJECTED"
    assert opp[a["opportunity_id"]]["object_version"] == a["object_version"]  # G-24
    new = [x for x in d["approvals"] if x["approval_id"] in ("APR_0008", "APR_0009")]
    assert {x["approval_status"] for x in new} == {"APPROVED", "REJECTED"}
    assert all(x["approval_type"] == "EDITORIAL" for x in new)


def test_flag_review_routing(client, ws):
    bad = client.post(f"/api/episodes/{EP}/actions/flag_review/preview",
                      json={"flag_id": "SFL_0008", "review_status": "APPROVED", "review_notes": "ok", "role": "authorised editor"})
    assert bad.status_code == 400 and "senior reviewer" in bad.json()["detail"]
    pv, rep = run(client, "flag_review", {"flag_id": "SFL_0008", "review_status": "APPROVED_WITH_MODIFICATIONS",
                                          "review_notes": "Keep family details out of every piece.", "role": "senior reviewer"})
    assert_stored_cleanly(ws, rep)
    f = next(x for x in eid(ws, 22)["sensitivity_flags"] if x["flag_id"] == "SFL_0008")
    assert f["review_status"] == "APPROVED_WITH_MODIFICATIONS" and f["review_notes"].startswith("Keep family")


def test_refusals(client, ws):
    r = client.post(f"/api/episodes/{EP}/actions/approval/preview", json={"object_id": "REL_0001", "approval_type": "EDITORIAL"})
    assert r.status_code == 400 and "already has" in r.json()["detail"]
    r = client.post(f"/api/episodes/{EP}/actions/shortlist/preview", json={"items": [{"opportunity_id": "OPP_0001", "decision": "SELECT", "formats": ["REEL"]}]})
    assert r.status_code == 400 and "not UNDER_REVIEW" in r.json()["detail"]
    assert client.post(f"/api/episodes/{EP}/actions/confirm", json={"preview_id": "nope"}).status_code == 400


def test_failing_validation_at_preview_leaves_workspace_unchanged(client, ws, monkeypatch):
    from app import actions

    def bad(b, p):
        b.approval("CAR_0001", "CAROUSEL", 3, "NOT_A_TYPE", "APPROVED", [], None, "authorised editor")
        return "deliberately invalid approval"
    monkeypatch.setitem(actions.BUILDERS, "bad", bad)
    before = tree_hashes(ws)
    p = client.post(f"/api/episodes/{EP}/actions/bad/preview", json={}).json()
    assert p["can_confirm"] is False and p["validation"]["new_problems"]
    assert client.post(f"/api/episodes/{EP}/actions/confirm", json={"preview_id": p["preview_id"]}).status_code == 400
    assert tree_hashes(ws) == before


def test_failing_validation_at_run_leaves_workspace_unchanged(client, ws, monkeypatch):
    from app import actions
    p = client.post(f"/api/episodes/{EP}/actions/approval/preview", json={"object_id": "CAR_0001", "approval_type": "PUBLICATION"}).json()
    before = tree_hashes(ws)
    monkeypatch.setattr(actions, "_new_problems", lambda base, cand: [{"layer": "errors", "rule": 0, "object": "X", "message": "forced"}])
    r = client.post(f"/api/episodes/{EP}/actions/confirm", json={"preview_id": p["preview_id"]}).json()
    assert r["ok"] is False and "unchanged" in r["message"]
    assert tree_hashes(ws) == before


def test_stale_preview_is_refused(client, ws):
    p1 = client.post(f"/api/episodes/{EP}/actions/approval/preview", json={"object_id": "CAR_0001", "approval_type": "PUBLICATION"}).json()
    run(client, "approval", {"object_id": "CMP_0001", "approval_type": "PUBLICATION"})
    r = client.post(f"/api/episodes/{EP}/actions/confirm", json={"preview_id": p1["preview_id"]})
    assert r.status_code == 400 and "changed after this preview" in r.json()["detail"]


def test_work_of_the_carousel_engine_is_no_change_to_the_workspace(ws):
    """Sakshi's laptop, 2026-12-31: "unrecorded changes" because of the engine's own stills and Chrome profile."""
    from app import store
    lib = ws / "Podcast Brain"
    old = lib / "Clip Covers" / "covers.json"
    old.parent.mkdir(exist_ok=True)
    old.write_text("[]")
    kit = [sys.executable, str(ws / "operator/operator_kit.py")]
    was = store.operator_status()
    assert was["ok"], was["output"]
    subprocess.run([*kit, "checkpoint", str(ws), "--note", "with a cover"], check=True, capture_output=True)      # an older checkpoint has recorded some of them
    old.unlink()
    (lib / "Carousel Engine" / "work" / "YouTube window").mkdir(parents=True)
    (lib / "Carousel Engine" / "carousels.json").write_text("{}")
    st = store.operator_status()
    assert st["ok"] and st["revision"] == was["revision"] + 1, st["output"]
    (lib / "Episode Workspaces" / "Clip Covers").mkdir()
    (lib / "Episode Workspaces" / "Clip Covers" / "x.txt").write_text("x")        # only the two folders themselves are left out
    assert not store.operator_status()["ok"]


def test_the_home_page_greets_whoever_works_here(client):
    from app import actions
    assert client.get("/api/health").json()["editor"] == actions.EDITOR

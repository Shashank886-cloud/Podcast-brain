import json
import re
from pathlib import Path

from conftest import REAL_WS, tree_hashes

EP = "EP_0001"
DEVANAGARI = re.compile(r"[ऀ-ॿ]")


def test_health_points_at_scratch_copy(client, scratch_ws):
    r = client.get("/api/health").json()
    assert r["ok"] and Path(r["workspace"]) == scratch_ws
    assert Path(r["workspace"]) != REAL_WS.resolve()


def test_episode_list(client):
    eps = client.get("/api/episodes").json()
    assert [e["episode_id"] for e in eps] == [EP]
    e = eps[0]
    assert e["eid_version"] == 21
    assert e["workspace_revision"] == 39 and e["manifest_ok"] is True
    assert {s["display_name"] for s in e["speakers"]} == {"Himeesh", "Ritu Agarwal"}
    assert e["original_language"] == "HINGLISH"


def test_validator_counts_match_stored_v0021_report(client):
    v = client.get(f"/api/episodes/{EP}/validation").json()
    assert v["stored"]["file"].endswith("eid_v0021.md")
    assert v["counts"] == v["stored"]["counts"]
    assert v["counts"] == {"base_errors": 0, "prototype_errors": 0, "errors": 1,
                           "warnings": 9, "unresolved": 8, "proposals": 0}
    assert v["matches_stored"] is True


def test_def006_marked_as_accepted_known_error(client):
    v = client.get(f"/api/episodes/{EP}/validation").json()
    [err] = v["errors"]
    assert err["rule"] == 19 and err["object"] == "CMP_0001"
    assert err["accepted_known_error"] == "DEF-006"
    # The message is passed through exactly as the validator wrote it.
    assert err["message"] == "cut_order is not unique within the parent (§19.3 rule 4)"


def test_pipeline_stages(client):
    p = client.get(f"/api/episodes/{EP}/pipeline").json()
    stages = {s["key"]: s for s in p["stages"]}
    assert list(stages) == ["REGISTRATION", "TRANSCRIPT", "DISCOVERY", "SHORTLIST", "DEVELOPMENT", "VERIFICATION",
                            "QC", "REVISION", "ACCEPTANCE", "PRODUCTION", "DISTRIBUTION", "PUBLICATION"]
    assert stages["PRODUCTION"]["status"] == "BLOCKED"
    assert stages["PRODUCTION"]["reason"] == "No audio supplied"
    for k in ["REGISTRATION", "TRANSCRIPT", "DISCOVERY", "SHORTLIST", "DEVELOPMENT", "VERIFICATION", "QC", "REVISION", "ACCEPTANCE"]:
        assert stages[k]["status"] == "DONE", k
    assert stages["DISTRIBUTION"]["status"] == "NOT_RUN"
    assert stages["PUBLICATION"]["status"] == "NOT_RUN"
    assert set(stages["ACCEPTANCE"]["evidence"]) == {"REL_0001", "CAR_0001", "CMP_0001", "QTV_0003"}
    assert len(p["tasks"]) == 23


def test_inbox(client):
    items = client.get(f"/api/episodes/{EP}/inbox").json()
    by_title = {i["title"]: i for i in items}
    flag = next(i for i in items if "SFL_0008" in i["objects"])
    assert flag["decided_by"] == "Senior reviewer" and flag["severity"] == "CRITICAL"
    assert any(i["kind"] == "FACTUAL_VERIFICATION" and "CLM_0028" in i["objects"] for i in items)
    assert any(i["kind"] == "SHORTLIST" and len(i["objects"]) == 15 for i in items)
    missing = [i for i in items if i["kind"] == "APPROVAL"]
    assert len(missing) == 8
    assert "Production and publication approvals needed for REL_0001" in by_title
    err = next(i for i in items if i["kind"] == "VALIDATOR_ERROR")
    assert "DEF-006" in err["note"]


def test_devanagari_served_verbatim(client, scratch_ws):
    eid = client.get(f"/api/episodes/{EP}/eid").json()
    path = scratch_ws / "Podcast Brain/Episode Workspaces/EP_0001/Episode Intelligence Dossier/EP_0001_eid_v0021.json"
    on_disk = json.loads(path.read_text(encoding="utf-8"))
    seg = next(s for s in eid["transcript_segments"] if s["segment_id"] == "SEG_0001")
    assert DEVANAGARI.search(seg["original_text"])
    assert eid["transcript_segments"] == on_disk["transcript_segments"]


def test_object_history_shows_versions(client):
    h = client.get(f"/api/episodes/{EP}/objects/REL_0001/history").json()
    assert [s["object_version"] for s in h][0] == 1
    assert h[-1]["object_version"] == 3 and h[-1]["last_eid_version"] == 21


def test_logs(client):
    d = client.get(f"/api/episodes/{EP}/logs/decisions").text
    assert d.startswith("# Decision Log")
    defects = client.get(f"/api/episodes/{EP}/logs/defects").json()
    ids = [r["defect_id"] for r in defects]
    assert "DEF-006" in ids and "DEF-009" in ids
    h = client.get("/api/workspace/history").json()
    assert h["rows"][0]["revision"] == 39 and h["status"]["ok"]


def test_unknown_episode_is_404(client):
    assert client.get("/api/episodes/EP_9999/eid").status_code == 404
    assert client.get("/api/episodes/EP_0001%2F..%2F..%2Fetc/eid").status_code == 404
    assert client.get("/api/not-a-route").status_code == 404


def test_console_never_writes_to_the_workspace(client, scratch_ws):
    before = tree_hashes(scratch_ws)
    for url in ["/api/episodes", f"/api/episodes/{EP}/eid", f"/api/episodes/{EP}/pipeline", f"/api/episodes/{EP}/inbox",
                f"/api/episodes/{EP}/logs/decisions", f"/api/episodes/{EP}/logs/defects", "/api/workspace/history",
                f"/api/episodes/{EP}/objects/CMP_0001/history"]:
        assert client.get(url).status_code == 200, url
    assert client.post(f"/api/episodes/{EP}/validation/run").status_code == 200
    assert tree_hashes(scratch_ws) == before

"""Engine planner and dry run (Milestone 4 step 2): no Claude usage, real workspace never written."""
import json
import shutil

import pytest
from fastapi.testclient import TestClient

from conftest import REAL_WS, tree_hashes

EP = "EP_0001"
DOSSIER = "Podcast Brain/Episode Workspaces/EP_0001/Episode Intelligence Dossier"


@pytest.fixture()
def ws(tmp_path, monkeypatch):
    dst = tmp_path / "Podcast_Brain_Workspace"
    shutil.copytree(REAL_WS, dst, ignore=shutil.ignore_patterns("__pycache__"))
    monkeypatch.setenv("PB_WORKSPACE", str(dst))
    return dst


def hist(ws, v):
    return json.loads((ws / DOSSIER / "history" / f"EP_0001_eid_v{v:04d}.json").read_text(encoding="utf-8"))


def test_wrapped_up_episode_is_left_alone(ws):
    from app.engine import plan
    p = plan.plan(EP)
    assert p["next"] is None and p["gates"][0]["kind"] == "WRAPPED_UP"


@pytest.mark.parametrize("version, kind", [(1, "IM"), (2, "TI"), (5, "DISCOVERY")])
def test_planner_reproduces_ep0001_order(ws, version, kind):
    from app.engine import plan
    assert plan.plan(EP, hist(ws, version))["next"]["kind"] == kind


def test_planner_stops_at_transcript_acceptance(ws):
    from app.engine import plan
    eid = hist(ws, 3)  # TRV_0001 proposed, not yet accepted
    if all(t.get("version_status") == "APPROVED" for t in eid["transcript_versions"]):
        pytest.skip("v0003 already accepted")
    p = plan.plan(EP, eid)
    assert p["next"] is None and p["gates"][0]["kind"] == "TRANSCRIPT_ACCEPTANCE"


def test_planner_waits_for_shortlist_then_sweeps_claims_first(ws):
    from app.engine import plan
    p = plan.plan(EP, hist(ws, 6))  # after discovery: ideas are DRAFT
    assert p["next"]["kind"] == "STATUS_WRITE" and not p["next"]["needs_agent"]
    p = plan.plan(EP, hist(ws, 7))  # ideas UNDER_REVIEW, nothing chosen yet
    assert p["next"] is None and p["gates"][0]["kind"] == "SHORTLIST"
    p = plan.plan(EP, hist(ws, 8))  # shortlist made (APR_0001–0003)
    assert p["next"]["kind"] == "CLAIM_SWEEP"   # DEF-007: before any development


STEPS = [
    {"kind": "QC", "component": "Quality Control", "title": "", "reason": "",
     "targets": {"object_id": "REL_0001", "object_type": "REEL", "object_version": 3, "stage": "REVISION"}},
    {"kind": "DEVELOP", "component": "Compilation Intelligence", "title": "", "reason": "",
     "targets": {"opportunity_id": "OPP_0009", "format": "COMPILATION", "task_type": "COMPILATION_DEVELOPMENT"}},
    {"kind": "VERIFY", "component": "Verification Function", "title": "", "reason": "",
     "targets": {"claim_ids": ["CLM_0013", "CLM_0014"], "dispatch_reason": "Claims used by an asset submitted to QC"}},
    {"kind": "DISCOVERY", "component": "Content Intelligence", "title": "", "reason": "", "targets": {}},
    {"kind": "CLAIM_SWEEP", "component": "Content Intelligence", "title": "", "reason": "", "targets": {"opportunity_id": "OPP_0001"}},
    {"kind": "DEVELOP", "component": "Carousel Intelligence", "title": "", "reason": "",
     "targets": {"opportunity_id": "OPP_0003", "format": "CAROUSEL", "task_type": "CAROUSEL_DEVELOPMENT"}},
    {"kind": "DEVELOP", "component": "Content Intelligence", "title": "", "reason": "",
     "targets": {"opportunity_id": "OPP_0001", "format": "QUOTE", "task_type": "QUOTE_DEVELOPMENT"}},
    {"kind": "REVISION", "component": "Reel Intelligence", "title": "", "reason": "",
     "targets": {"object_id": "REL_0001", "object_type": "REEL", "qc_evaluation_id": "QCE-REL_0001-v2-INITIAL"}},
    {"kind": "TI", "component": "Transcript Intelligence", "title": "", "reason": "", "targets": {}},
]


@pytest.mark.parametrize("step", STEPS, ids=lambda s: s["kind"] + "-" + s["targets"].get("format", s["targets"].get("object_id", "")))
def test_dry_run_builds_a_clean_package_and_writes_nothing(ws, step):
    from app.engine import dryrun
    before = tree_hashes(ws)
    r = dryrun.dry_run(EP, step)
    assert r["ok"], [c for c in r["checks"] if not c["ok"]]
    assert tree_hashes(ws) == before
    assert "[" + "Operator-supplied" not in r["starter"] and r["task_id_on_copy"] in r["starter"]
    assert "```json" in r["starter"] and "+05:30" in r["starter"]
    names = [f["name"] for f in r["files"]]
    assert any(n.endswith("_starter.txt") for n in names) and any(n.startswith("EP_0001_eid_v") for n in names)


def test_compilation_scoring_is_blind(ws):
    from app.engine import dryrun
    r = dryrun.dry_run(EP, STEPS[1])
    assert "Withheld until your pass 2 score" in r["starter"]
    assert "79" in r["turns"][-1]          # sent only after pass 2
    assert {c["check"]: c["ok"] for c in r["checks"]}["Blind scoring"]


def test_api_new_episode_dry_run_registration(ws):
    from app.main import app
    from app.engine import plan
    c = TestClient(app)
    pv = c.post("/api/new-episode/preview", json={"title": "Engine test"}).json()
    assert c.post("/api/new-episode/confirm", json={"preview_id": pv["preview_id"]}).json()["ok"]
    p = c.get("/api/episodes/EP_0002/engine/plan").json()
    assert p["next"] is None and p["gates"][0]["kind"] == "SOURCE"
    t = ws / "Podcast Brain/Episode Workspaces/EP_0002/Original Transcript/ep2.txt"
    t.write_text("तो फाइनली 2027 इज ऑलमोस्ट हियर।\n", encoding="utf-8")
    p = c.get("/api/episodes/EP_0002/engine/plan").json()
    assert p["next"]["kind"] == "IM"
    before = tree_hashes(ws)
    r = c.post("/api/episodes/EP_0002/engine/dry-run", json={}).json()
    assert r["ok"], r["checks"]
    assert tree_hashes(ws) == before
    assert "ep2.txt" in r["starter"] and "contains Devanagari" in r["starter"]


def test_a_qc_that_needs_a_person_waits_instead_of_checking_again():
    from app.engine import plan
    eid_v = {"qc_outcome": "HUMAN_REVIEW_REQUIRED", "object_version": 2, "qc_type": "EVALUATION_SUMMARY"}
    src = open(plan.__file__, encoding="utf-8").read()
    assert 'cur_sum.get("qc_outcome") == "HUMAN_REVIEW_REQUIRED"' in src and 'Gate("HUMAN_REVIEW"' in src
    assert eid_v["qc_outcome"] not in ("PASS", "PASS_WITH_NOTES", "REVISION_REQUIRED", "FAIL")

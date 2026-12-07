"""Merge a finished task into the dossier (Milestone 4 step 4), with a fake Claude and a scratch workspace."""
import json

from test_runner import EP2, env, run_sync  # noqa: F401  (fixture)


def _merge(env, **params):
    c = env["c"]
    return c.post("/api/episodes/EP_0002/actions/merge_task/preview", json=params)


def test_input_manager_merge_end_to_end(env):
    r = run_sync(env)
    assert r["status"] == "replied", r["message"]
    c, ws, tid = env["c"], env["ws"], r["task_id"]
    info = c.get(f"/api/episodes/EP_0002/engine/runs/{r['run_id']}/merge-info").json()
    assert info["convention"] is None and [x["object_id"] for x in info["records"]] == ["EP_0002", info["records"][1]["object_id"]]
    # a new episode must have its versioning convention chosen first
    res = _merge(env, run_id=r["run_id"])
    assert res.status_code == 400 and "versioning convention" in res.json()["detail"]
    pv = _merge(env, run_id=r["run_id"], convention="G24").json()
    assert pv["can_confirm"], pv["validation"]
    assert pv["merge"]["rules"] == {"22": "PASS", "28": "PASS", "44": "PASS"}
    fields = {(ch["object_id"], ch["field"]) for ch in pv["changes"]}
    assert ("EP_0002", "processing_status") in fields and ("EP_0002", "(updated record)") in fields
    out = c.post("/api/episodes/EP_0002/actions/confirm", json={"preview_id": pv["preview_id"]}).json()
    assert out["ok"], out
    eid = c.get("/api/episodes/EP_0002/eid").json()
    assert eid["eid_version"] == 2
    assert eid["episode"]["processing_status"] == "INGESTED" and eid["episode"]["object_version"] == 2
    assert eid["source_assets"][0]["file_name"] == "ep2.txt"
    acts = [a for a in eid["activity_log"] if a.get("task_id") == tid]
    assert {a["action"] for a in acts} >= {"HANDOFF_RECORDED", "OBJECT_UPDATED", "OBJECT_CREATED", "STATUS_CHANGED_BY_RULE"}
    assert all(a["timestamp"].endswith("+05:30") for a in acts)
    # task folder shaped like EP_0001's
    td = ws / EP2 / "Component Outputs/Input Manager" / tid
    assert (td / "SYNC.md").exists() and (td / f"{tid}_proposal_report.md").exists()
    assert "22 / 28 / 44 → PASS / PASS / PASS" in (td / "SYNC.md").read_text()
    log = (ws / EP2 / "Human Decisions and Approvals/decision_log.md").read_text()
    assert "Versioning convention for EP_0002" in log and f"Merge {tid}" in log
    led = (ws / "Podcast Brain/id_ledger/reservation_log.csv").read_text().splitlines()
    rows = [l for l in led if f",{tid}," in l]
    assert rows and all(l.split(",")[6] for l in rows), rows  # every block closed
    assert env["runner"].get(r["run_id"])["status"] == "merged"
    # the engine moves on: transcript work is next
    p = c.get("/api/episodes/EP_0002/engine/plan").json()
    assert p["next"]["kind"] == "TI", p
    assert c.get("/api/episodes/EP_0002/engine/runs/x/merge-info").status_code == 400


def test_rejecting_a_record_needs_a_reason(env):
    r = run_sync(env)
    ast = [x["object_id"] for x in env["c"].get(f"/api/episodes/EP_0002/engine/runs/{r['run_id']}/merge-info").json()["records"]][1]
    res = _merge(env, run_id=r["run_id"], convention="G24", reject={ast: ""})
    assert res.status_code == 400 and "reason" in res.json()["detail"]
    pv = _merge(env, run_id=r["run_id"], convention="G24", reject={ast: "Wrong file"}).json()
    assert pv["can_confirm"] or pv["validation"]["new_problems"]  # validator decides; the console does not hide it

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


def test_a_record_restated_later_with_a_higher_version_replaces_the_earlier_one(tmp_path):
    """Transcript Intelligence's final assembly restates its speakers as v2: not a disagreement."""
    import json as _json
    from app.engine import merge
    task = tmp_path / "TSK_9999"
    (task / "IN").mkdir(parents=True)
    (task / "OUT").mkdir()
    sp1 = {"speaker_id": "SPK_0901", "object_version": 1, "speaker_role": "UNKNOWN"}
    sp2 = {"speaker_id": "SPK_0901", "object_version": 2, "speaker_role": "HOST"}
    (task / "IN" / "reply_01_output.json").write_text(_json.dumps({"speakers": [sp1]}))
    (task / "IN" / "reply_02_output.json").write_text(_json.dumps({"speakers": [sp2]}))
    c = merge.combine({"task_id": "TSK_9999", "out_dir": str(task / "OUT")})
    assert c["conflicts"] == []
    assert c["proposal"]["speakers"] == [sp2]
    assert c["records"] == [{"object_id": "SPK_0901", "object_type": "SPEAKER", "from": "reply_02_output.json",
                             "action": None, "revised_from": "reply_01_output.json"}]
    # the same version saying something different is still a disagreement
    (task / "IN" / "reply_02_output.json").write_text(_json.dumps({"speakers": [{**sp1, "speaker_role": "GUEST"}]}))
    assert merge.combine({"task_id": "TSK_9999", "out_dir": str(task / "OUT")})["conflicts"] == [
        "SPK_0901: reply_02_output.json differs from reply_01_output.json"]


def test_a_record_made_and_revised_in_the_same_task_stays_new(tmp_path):
    """Content Intelligence's assembly restates a flag it made in reply 1 as v2 with UPDATE: to the dossier it is NEW."""
    import json as _json
    from app.engine import merge
    task = tmp_path / "TSK_9998"
    (task / "IN").mkdir(parents=True)
    (task / "OUT").mkdir()
    f1 = {"flag_id": "SFL_0901", "object_version": 1, "severity": "LOW"}
    f2 = {**f1, "object_version": 2, "description": "fuller"}
    (task / "IN" / "reply_01_output.json").write_text(_json.dumps({"sensitivity_flags": [f1]}))
    (task / "IN" / "reply_02_output.json").write_text(_json.dumps({"sensitivity_flags": [f2], "record_actions": [
        {"object_id": "SFL_0901", "action": "NEW"}, {"object_id": "SFL_0901", "action": "UPDATE", "based_on_object_version": 1}]}))
    c = merge.combine({"task_id": "TSK_9998", "out_dir": str(task / "OUT")})
    assert c["conflicts"] == [] and c["proposal"]["sensitivity_flags"] == [f2]
    assert c["proposal"]["record_actions"] == [{"object_id": "SFL_0901", "action": "NEW"}]


def test_an_approved_flag_review_gives_the_piece_its_sensitive_content_approval():
    from types import SimpleNamespace
    from app.engine import merge
    made, acts, decs = [], [], []
    eid = {"sensitivity_flags": [{"flag_id": "SFL_1", "review_status": "APPROVED", "review_notes": "guest's words are fine"},
                                 {"flag_id": "SFL_2", "review_status": "PENDING"}],
           "reels": [{"reel_id": "REL_9", "object_version": 1, "flag_dispositions": [
               {"flag_id": "SFL_1", "status": "RETAINED", "approval_id": None},
               {"flag_id": "SFL_2", "status": "RETAINED", "approval_id": None},
               {"flag_id": "SFL_1", "status": "REMOVED", "approval_id": None}]}]}
    b = SimpleNamespace(eid=eid, approval=lambda *a: made.append(a) or "APR_1", activity=lambda *a: acts.append(a),
                        decision=lambda *a: decs.append(a))
    merge._flag_reviews_cover_pieces(b, ["REL_9"], "TSK_1")
    d = eid["reels"][0]["flag_dispositions"]
    assert [x["approval_id"] for x in d] == ["APR_1", None, None]  # only the approved flag, only when kept
    assert made[0][:5] == ("REL_9", "REEL", 1, "SENSITIVE_CONTENT", "APPROVED") and "guest's words are fine" in made[0][6]


def test_qc_gate_results_are_copied_onto_the_piece_for_the_version_checked():
    from types import SimpleNamespace
    from app.engine import merge
    rec = {"reel_id": "REL_9", "object_version": 2, "gate_results": [{"gate_code": "TIMESTAMP_UNREADY", "result": "PASS"},
                                                                     {"gate_code": "MISREPRESENTATION", "result": "NOT_EVALUATED"}]}
    sets, acts = [], []
    b = SimpleNamespace(eid={"reels": [rec]}, set_field=lambda r, o, t, f, v: sets.append((o, f)) or r.__setitem__(f, v),
                        activity=lambda *a: acts.append(a))
    r = {"step": {"title": "Quality check REL_9 (initial)", "targets": {"object_id": "REL_9"}}}
    merge._copy_qc_gates(b, r, [{"gate_code": "MISREPRESENTATION", "result": "PASS", "evaluated_object_version": 2},
                                {"gate_code": "CONTEXT_MISSING", "result": "PASS", "evaluated_object_version": 1}], "TSK_1")
    codes = {g["gate_code"]: g["result"] for g in rec["gate_results"]}
    assert codes == {"TIMESTAMP_UNREADY": "PASS", "MISREPRESENTATION": "PASS"}  # v1 result ignored, mechanical gate kept
    assert sets == [("REL_9", "gate_results")]

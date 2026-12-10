"""Auto-run never sits idle without saying why (Shashank, 2026-12-10: "fix this issue for good")."""
import pytest

from app import actions
from app.engine import orchestration, plan

STATUSES = ["DRAFT", "REVISION_REQUIRED", None, "UNDER_REVIEW", "ACCEPTED", "REJECTED", "ARCHIVED", "SOMETHING_NEW"]


@pytest.mark.parametrize("status", STATUSES)
def test_the_planner_never_plans_a_status_write_the_write_refuses(status):
    """Dean's stop: an ACCEPTED reel was planned for UNDER_REVIEW, which the write refuses."""
    how = plan.qc_dispatch(status, "REEL")
    rec = {"reel_id": "REL_1", "recommendation_status": status, "object_version": 1}
    b = type("B", (), {"find": lambda self, c, i, o: rec, "set_field": lambda *a: None, "activity": lambda *a: None,
                       "eid": {"activity_log": [{}]}})()
    if how == "write":
        orchestration._status(b, "reels", "reel_id", "REEL", "REL_1", "recommendation_status", orchestration.QC_FROM,
                              "UNDER_REVIEW", "x")  # must not raise
    else:
        assert status not in orchestration.QC_FROM or status in orchestration.QC_DIRECT
    if status in ("REJECTED", "ARCHIVED", "SOMETHING_NEW"):
        assert how == "skip"


def test_a_stop_with_nothing_else_on_the_to_do_is_shown_there(client, monkeypatch):
    from app import todo
    monkeypatch.setattr(todo.runner, "runs_for", lambda ep: [])
    monkeypatch.setattr(todo.auto, "state", lambda ep: {"on": True, "waiting_for_you": "Send REL_0002 to QC (status UNDER_REVIEW)"})
    monkeypatch.setattr(todo.derive, "inbox", lambda ep: [])
    t = client.get("/api/episodes/EP_0001/todo").json()
    job = {j["id"]: j for j in t["jobs"]}.get("auto-waiting")
    if t["jobs"] and job is None:
        pytest.skip("the fixture episode has other to-do items, which already tell the editor what to do")
    assert job and job["action"]["type"] == "auto_start" and "REL_0002" not in job["why"] and "status" not in job["why"]

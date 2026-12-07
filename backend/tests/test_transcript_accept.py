"""Accept the transcript and confirm speakers, checked against EP_0001's own v0003 → v0004 step."""
import json
from pathlib import Path

import pytest

from test_engine import hist, ws  # noqa: F401  (fixture)


def _candidate(ws, params):
    from app import actions, transcript_accept
    eid = hist(ws, 3)
    b = actions.Builder("EP_0001", eid)
    summary = transcript_accept.build_transcript_acceptance(b, params)
    return b, summary


def test_reproduces_ep0001_acceptance_under_g24(ws):
    b, summary = _candidate(ws, {"transcript_version_id": "TRV_0001", "reason": "Read through; matches the supplied file",
                                 "apply_change_request": True,
                                 "speakers": [{"speaker_id": "SPK_0001", "display_name": "Himeesh"},
                                              {"speaker_id": "SPK_0002", "display_name": "Ritu Agarwal"}]})
    e, v4 = b.eid, hist(ws, 4)
    t = e["transcript_versions"][0]
    assert t["version_status"] == "APPROVED" and t["object_version"] == hist(ws, 3)["transcript_versions"][0]["object_version"]
    for k in ("speaker_ids", "current_transcript_version_id", "original_language", "languages_present"):
        assert e["episode"][k] == v4["episode"][k]          # same values the editor applied in EP_0001
    assert e["episode"]["object_version"] == 3               # languages are content: one increment
    assert [s["display_name"] for s in e["speakers"]] == ["Himeesh", "Ritu Agarwal"]
    assert all(s["identification_status"] == "IDENTIFIED" and s["provenance"]["provenance_type"] == "HUMAN_VERIFIED" for s in e["speakers"])
    assert all(a["timestamp"].endswith("+05:30") for a in e["activity_log"][-4:])
    assert len(b.decisions) == 2 and "TRV_0001" in summary


def test_candidate_validates_cleanly(ws, tmp_path):
    from app import actions, store
    b, _ = _candidate(ws, {"transcript_version_id": "TRV_0001", "reason": "ok", "apply_change_request": True,
                           "speakers": [{"speaker_id": "SPK_0001", "display_name": "Himeesh"}]})
    b.eid["eid_version"] = 4
    cand = tmp_path / "cand.json"
    cand.write_text(json.dumps(b.eid, ensure_ascii=False))
    prev = ws / "Podcast Brain/Episode Workspaces/EP_0001/Episode Intelligence Dossier/history/EP_0001_eid_v0003.json"
    d = tmp_path / "v"; d.mkdir()
    rep = actions._validate("EP_0001", cand, prev, d)["report"]
    assert not rep["base_errors"] and not rep["errors"], rep["errors"][:3]


def test_needs_a_reason_and_a_draft(ws):
    from app.actions import ActionError
    with pytest.raises(ActionError, match="why you accept"):
        _candidate(ws, {"transcript_version_id": "TRV_0001"})
    with pytest.raises(ActionError, match="not in this episode"):
        _candidate(ws, {"transcript_version_id": "TRV_0009", "reason": "x"})

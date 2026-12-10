"""Simple mode on the Review page: one state, at most one button, honest ticks, no codes."""
from types import SimpleNamespace

import pytest

from app import actions, review


def test_codes_are_taken_out_of_plain_sentences():
    assert review._no_codes("Primary version for this idea's accepted QUOTE recommendation (APR_0043).") == \
        "Primary version for this idea's accepted QUOTE recommendation."


def _builder(approvals):
    eid = {"quote_versions": [{"quote_version_id": "QTV_1", "object_version": 1, "qc_outcome": "PASS"}], "approvals": approvals}
    made = []
    b = SimpleNamespace(ep="EP_X", eid=eid, find=lambda c, i, o: eid[c][0])
    return b, made


def test_approve_all_gives_every_missing_approval_at_once(monkeypatch):
    b, made = _builder([{"object_id": "QTV_1", "approval_type": "PRODUCTION", "approval_status": "APPROVED", "object_version": 1}])
    monkeypatch.setattr(actions, "build_approval", lambda b_, p: made.append(p["approval_type"]) or p["approval_type"])
    review.build_approve_all(b, {"object_id": "QTV_1"})
    assert made == ["EDITORIAL", "PUBLICATION"]


def test_approve_all_on_an_approved_piece_says_so(monkeypatch):
    b, _ = _builder([{"object_id": "QTV_1", "approval_type": k, "approval_status": "APPROVED", "object_version": 1}
                     for k in ("EDITORIAL", "PUBLICATION")])
    with pytest.raises(actions.ActionError, match="already approved"):
        review.build_approve_all(b, {"object_id": "QTV_1"})

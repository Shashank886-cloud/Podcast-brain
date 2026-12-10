"""A guest's high-impact claims are signed off as the guest's own story (Shashank's standing rule)."""
from app import guest_words
from app.engine import settings as cfg


def test_only_the_guests_unsigned_high_impact_attributed_claims_are_pending(monkeypatch):
    monkeypatch.setattr(cfg, "skips_fact_check", lambda ep, eid, c: c["speaker_id"] == "SPK_G")
    monkeypatch.setattr(cfg, "load", lambda: {"fact_check": "not_guest"})
    eid = {"reels": [{"reel_id": "REL_1", "object_version": 2, "claim_ids": ["C1", "C2", "C3", "C4"],
                      "claim_presentations": [{"claim_id": "C1", "presentation_mode": "ATTRIBUTED"},
                                              {"claim_id": "C2", "presentation_mode": "ASSERTED"}]}],
           "factual_claims": [
               {"claim_id": "C1", "speaker_id": "SPK_G", "is_high_impact": True, "verification_status": "PENDING_VERIFICATION", "object_version": 1},
               {"claim_id": "C2", "speaker_id": "SPK_G", "is_high_impact": True, "verification_status": "NOT_CHECKED", "object_version": 1},
               {"claim_id": "C3", "speaker_id": "SPK_H", "is_high_impact": True, "verification_status": "NOT_CHECKED", "object_version": 1},
               {"claim_id": "C4", "speaker_id": "SPK_G", "is_high_impact": False, "verification_status": "NOT_CHECKED", "object_version": 1}],
           "approvals": []}
    assert [c["claim_id"] for c in guest_words.pending("EP_X", eid, "REL_1")] == ["C1"]
    eid["approvals"].append({"object_id": "C1", "approval_type": "FACTUAL_VERIFICATION", "approval_status": "APPROVED", "object_version": 1,
                             "notes": "Signed off for REL_1 v1."})
    assert [c["claim_id"] for c in guest_words.pending("EP_X", eid, "REL_1")] == ["C1"]  # an earlier version's sign-off
    eid["approvals"][-1]["notes"] = "Signed off for REL_1 v2."
    assert guest_words.pending("EP_X", eid, "REL_1") == []


def test_with_fact_checking_off_every_claim_is_skipped_and_show_text_is_signed_off(monkeypatch):
    monkeypatch.setattr(cfg, "load", lambda: {"fact_check": "off"})
    assert cfg.skips_fact_check("EP_X", {}, {"speaker_id": None}) is True
    eid = {"reels": [{"reel_id": "REL_1", "claim_ids": [],
                      "claim_presentations": [{"claim_id": "C1", "presentation_mode": "ASSERTED"},
                                              {"claim_id": "C2", "presentation_mode": "ASSERTED"}]}],
           "factual_claims": [
               {"claim_id": "C1", "is_high_impact": False, "verification_status": "VERIFIED", "verified_claim_version": 3, "object_version": 4},
               {"claim_id": "C2", "is_high_impact": False, "verification_status": "VERIFIED", "verified_claim_version": 4, "object_version": 4}],
           "approvals": []}
    # C1's check is for an older version (the loop on Dean's reel 1), so it is signed off; C2's check stands
    assert [c["claim_id"] for c in guest_words.pending("EP_X", eid, "REL_1")] == ["C1"]

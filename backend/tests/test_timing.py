"""Start and end times for reels, carousels, compilations, quote cards and their cuts and slides."""
import csv
import io

from app import timing

EP = "EP_0001"


def test_reel_shows_each_cut_and_the_whole_stretch(client):
    t = client.get(f"/api/episodes/{EP}/timings").json()
    reel = t["REL_0001"]
    assert [p["id"] for p in reel["parts"]] == ["CUT_0001", "CUT_0002", "CUT_0003", "CUT_0004", "CUT_0005"]
    assert [timing.range_text(r) for r in reel["parts"][0]["ranges"]] == ["31:03 to about 31:19"]
    # touching cuts join up in the whole-piece view; the gap where the reel skips a part stays a gap
    assert [timing.range_text(r) for r in reel["ranges"]] == ["31:03 to about 31:50", "32:12 to about 33:50"]
    assert reel["approx"] is True and reel["timed"] is True


def test_carousel_has_a_time_per_slide(client):
    car = client.get(f"/api/episodes/{EP}/timings").json()["CAR_0001"]
    assert car["timed"] and car["first_ms"] == 2650000
    assert all(p["id"].startswith("SLD_") for p in car["parts"]) and len(car["parts"]) >= 5


def test_every_piece_kind_is_covered(client):
    t = client.get(f"/api/episodes/{EP}/timings").json()
    for oid in ("CMP_0001", "QTV_0003", "OPP_0001", "CUT_0016", "SLD_0001"):
        assert t[oid]["timed"], oid
    # segments with no time in the transcript are named, not filled in
    assert t["OPP_0001"]["untimed_segment_ids"] == ["SEG_0447", "SEG_0456"]


def test_csv_for_the_editor(client):
    r = client.get(f"/api/episodes/{EP}/timings.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(r.text)))
    first = next(x for x in rows if x["part_id"] == "CUT_0001")
    assert (first["piece"], first["start"], first["end"], first["end_is_a_guess"]) == ("reel", "31:03", "31:19", "yes")


def _eid(segs, cut=None):
    return {"episode": {"current_transcript_version_id": "TRV_0001"},
            "transcript_versions": [{"transcript_version_id": "TRV_0001",
                                     "segment_membership": [{"segment_id": s["segment_id"], "order_index": i} for i, s in enumerate(segs)]}],
            "transcript_segments": segs, "cuts": [cut] if cut else [], "reels": []}


def seg(n, start=None, end=None, status="VERIFIED"):
    return {"segment_id": f"SEG_{n:04d}", "start_ms": start, "end_ms": end, "timestamp_status": status}


def test_whisper_times_are_used_as_they_are():
    e = _eid([seg(1, 0, 4000), seg(2, 4000, 9500), seg(3, 9500, 12000)])
    [r] = timing.Timeline(e).ranges(["SEG_0002", "SEG_0003"])[0]
    assert (r["start_ms"], r["end_ms"], r["end_guessed"], r["provisional"]) == (4000, 12000, False, False)
    assert timing.range_text(r) == "0:04 to 0:12"


def test_no_times_at_all_is_reported_not_invented():
    e = _eid([seg(1), seg(2)])
    span = timing.timings({**e, "quote_versions": [{"quote_version_id": "QTV_0001", "source_segment_ids": ["SEG_0001"]}]})["QTV_0001"]
    assert span["timed"] is False and span["ranges"] == [] and span["untimed_segment_ids"] == ["SEG_0001"]


def test_cut_record_times_win_over_segments():
    e = _eid([seg(1, 1000, 2000), seg(2, 2000, 3000)],
             {"cut_id": "CUT_0001", "source_segment_ids": ["SEG_0001", "SEG_0002"], "source_start_ms": 1500,
              "source_end_ms": 2800, "timestamp_status": "VERIFIED"})
    [r] = timing.timings(e)["CUT_0001"]["ranges"]
    assert (r["start_ms"], r["end_ms"], r["from"]) == (1500, 2800, "cut")


def test_last_segment_with_no_end_and_no_media_length_has_no_end():
    e = _eid([seg(1, 1000), seg(2, 5000)])
    [r] = timing.Timeline(e).ranges(["SEG_0002"])[0]
    assert r["end_ms"] is None and timing.range_text(r) == "from 0:05 (end not known)"


def test_hour_long_times():
    assert timing.clock(3_725_000) == "1:02:05"

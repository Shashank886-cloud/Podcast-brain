from conftest import tree_hashes

EP = "EP_0001"


def _search(client, q, **kw):
    r = client.get("/api/search", params={"q": q, **kw})
    assert r.status_code == 200
    return r.json()


def test_exact_id_comes_first(client):
    r = _search(client, "SFL_0008")
    first = r["groups"][0]
    assert first["label"] == "Sensitivity flags"
    assert first["items"][0]["id"] == "SFL_0008"
    assert first["items"][0]["href"] == f"/ep/{EP}/transcript?q=SFL_0008"


def test_devanagari_matched_verbatim_and_snippet_not_cut_inside_a_word(client):
    r = _search(client, "निकुंज")
    labels = {g["label"] for g in r["groups"]}
    assert {"Ideas", "Claims", "Sensitivity flags", "Transcript"} <= labels
    for g in r["groups"]:
        for it in g["items"]:
            assert "निकुंज" in it["snippet"]
            body = it["snippet"].strip("…")
            # a snippet never starts with a dependent vowel sign or virama
            assert not ("ा" <= body[0] <= "्")


def test_every_word_must_match(client):
    assert _search(client, "goal josh")["total"] == 1
    assert _search(client, "goal josh zzzqqq")["total"] == 0
    assert _search(client, "")["total"] == 0


def test_logs_are_searchable(client):
    r = _search(client, "DEF-006")
    items = [i for g in r["groups"] for i in g["items"]]
    assert items[0]["id"] == "DEF-006" and items[0]["exact"]
    assert items[0]["href"] == f"/ep/{EP}/logs?tab=defects#DEF-006"


def test_unknown_episode_is_404(client):
    assert client.get("/api/search", params={"q": "x", "ep": "EP_9999"}).status_code == 404


def test_search_never_writes(client, scratch_ws):
    before = tree_hashes(scratch_ws)
    for q in ("fail", "SFL_0008", "निकुंज", "REL_0001"):
        _search(client, q)
    assert tree_hashes(scratch_ws) == before

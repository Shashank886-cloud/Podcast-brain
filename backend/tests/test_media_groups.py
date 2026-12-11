"""The Media page groups files under plain headings instead of a flat list of paths (Shashank, 2026-12-11)."""
from app import store

EP = "EP_0001"


def test_media_files_are_grouped_by_piece(client):
    fd = store.episode_dir(EP) / "Final Deliverables"
    made = [fd / "PRD_0001" / "REL_0001_final.mp4",
            fd / "PRD_0001" / "work" / "grabs_attempt2" / "12_CUT_0073_19_70.00s.png",
            fd / "PRD_0004" / "CMP_0001.mp4",
            fd / "Carousel images" / "CAR_0001 v2" / "Bold" / "CAR_0001_slide_03.png",
            fd / "PRD_9999" / "odd.mp4",
            fd / "loose.png"]
    for f in made:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"x")
    try:
        items = {i["path"].split("Final Deliverables/")[-1]: i for i in client.get(f"/api/episodes/{EP}/media").json()["items"]}
        reel = items["PRD_0001/REL_0001_final.mp4"]
        assert reel["section"] == "reels" and reel["label"] == "Finished video" and reel["group_title"].startswith("Reel 1")
        grab = items["PRD_0001/work/grabs_attempt2/12_CUT_0073_19_70.00s.png"]
        assert grab["section"] == "working" and grab["label"] == "Frame 12" and grab["group_title"].startswith("Reel 1")
        assert items["PRD_0004/CMP_0001.mp4"]["section"] == "compilations"
        slide = items["Carousel images/CAR_0001 v2/Bold/CAR_0001_slide_03.png"]
        assert (slide["section"], slide["style"], slide["label"]) == ("carousels", "Bold", "Slide 3")
        assert slide["group_title"].startswith("Carousel 1 · version 2")
        assert items["PRD_9999/odd.mp4"]["section"] == "other"
        assert items["loose.png"]["section"] == "other"
        assert all("modified" in i for i in items.values())
    finally:
        for f in made:
            f.unlink()

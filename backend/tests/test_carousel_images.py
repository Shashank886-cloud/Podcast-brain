"""Part 3 of the simpler console: ready-to-post carousel images from stills of the episode video."""
import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from conftest import REAL_WS

EP = "EP_0001"
needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs FFmpeg")


@pytest.fixture(scope="module")
def video(tmp_path_factory):
    if not shutil.which("ffmpeg"):
        pytest.skip("needs FFmpeg")
    out = tmp_path_factory.mktemp("vid") / "EP_0001_episode.mp4"
    # 50 minutes at one frame a second: long enough to reach the carousel's slides (44:10 to 49:16).
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=1:d=3000",
                    "-c:v", "libx264", "-preset", "ultrafast", "-g", "10", "-pix_fmt", "yuv420p", str(out)], check=True)
    return out


@pytest.fixture()
def api(tmp_path, monkeypatch):
    dst = tmp_path / "Podcast_Brain_Workspace"
    shutil.copytree(REAL_WS, dst, ignore=shutil.ignore_patterns("__pycache__"))
    monkeypatch.setenv("PB_WORKSPACE", str(dst))
    from app.main import app
    return TestClient(app), dst / "Podcast Brain" / "Episode Workspaces" / EP


def test_without_a_video_it_says_what_to_add(api):
    client, _ = api
    r = client.get(f"/api/episodes/{EP}/carousel-images/CAR_0001").json()
    assert r["made"] is False and r["can_make"] is False and "episode video" in r["why_not"]
    assert len(r["slides"]) == 9
    bad = client.post(f"/api/episodes/{EP}/carousel-images/CAR_0001", json={"do": "make"})
    assert bad.status_code == 400 and "episode video" in bad.json()["detail"]
    assert client.get(f"/api/episodes/{EP}/carousel-images/CAR_9999").status_code == 404


@needs_ffmpeg
def test_make_pick_and_download(api, video):
    client, epdir = api
    shutil.copy(video, epdir / "Source Media" / video.name)
    eid_before = (epdir / "Episode Intelligence Dossier").stat().st_mtime_ns
    r = client.post(f"/api/episodes/{EP}/carousel-images/CAR_0001", json={"do": "make"}).json()
    assert r["made"] and r["video"] == video.name
    assert r["folder"] == "Final Deliverables/Carousel images/CAR_0001 v3"
    s1 = r["slides"][0]
    assert len(s1["candidates"]) == 3 and s1["when"].startswith("44:18")
    assert [c["at"] for c in s1["candidates"]] == ["44:26", "44:38", "44:50"]
    for style in ("Bold", "Minimal", "Warm"):
        f = epdir / s1["images"][style]["path"]
        assert Image.open(f).size == (1080, 1350)
    assert r["ready"] and r["summary"] == "Every slide passed the words check."
    assert any("not marked OK to post" in n["text"] for n in r["notes"])

    other = next(i for i in range(3) if i != s1["pick"])
    r2 = client.post(f"/api/episodes/{EP}/carousel-images/CAR_0001", json={"do": "pick", "slide_id": "SLD_0001", "still": other}).json()
    assert r2["slides"][0]["pick"] == other
    assert client.post(f"/api/episodes/{EP}/carousel-images/CAR_0001", json={"do": "pick", "slide_id": "SLD_0001", "still": 7}).status_code == 400

    r3 = client.post(f"/api/episodes/{EP}/carousel-images/CAR_0001", json={"do": "style", "style": "Warm"}).json()
    assert r3["style"] == "Warm"
    z = client.get(f"/api/episodes/{EP}/carousel-images/CAR_0001/zip?style=Warm")
    assert z.status_code == 200 and z.headers["content-type"] == "application/zip"
    import io, zipfile
    assert len(zipfile.ZipFile(io.BytesIO(z.content)).namelist()) == 9

    # Stills stay out of the Media list; the finished slides show there. The dossier is untouched.
    items = client.get(f"/api/episodes/{EP}/media").json()["items"]
    assert not any("_stills" in i["path"] for i in items)
    assert sum(1 for i in items if i["path"].startswith("Final Deliverables/Carousel images")) == 27
    assert (epdir / "Episode Intelligence Dossier").stat().st_mtime_ns == eid_before


def test_words_check_flags_slides_that_cannot_fit():
    from app import carousel_images as ci
    long = {"headline": "**" + "Bahut lambi baat " * 30 + "**", "body_text": "Ek do teen " * 200, "visual_direction": ""}
    _, fits = ci.render("Bold", None, long, 1, 1)
    assert fits is False
    checks = ci.word_checks({"factual_claims": [], "approvals": []}, {}, long, {"Bold": False, "Minimal": True, "Warm": True}, None)
    assert checks[0]["tone"] == "red" and "Bold" in checks[0]["text"]


def test_footer_lines_come_out_of_the_body():
    from app import carousel_images as ci
    s = {"headline": "H", "body_text": "One.\nRitu Agarwal ke sawaal (paraphrase)",
         "visual_direction": "ATTRIBUTION: footer 'Ritu Agarwal ke sawaal (paraphrase)'; no quotation marks | DISCLAIMER: none"}
    parts = ci.split_slide(s)
    assert parts["body"] == ["One."] and parts["foot"] == ["Ritu Agarwal ke sawaal (paraphrase)"]
    assert ci.runs("a **b** c") == [("a ", False), ("b", True), (" c", False)]
